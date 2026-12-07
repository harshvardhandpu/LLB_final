package com.legalanalyzer.controller;

import com.legalanalyzer.config.DocumentAccessConfiguration;
import com.legalanalyzer.service.DocumentAnalysisService;
import com.legalanalyzer.util.AIServiceClient;
import com.legalanalyzer.util.DocumentParser;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.SignatureAlgorithm;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.pdmodel.PDPageContentStream;
import org.apache.pdfbox.pdmodel.graphics.image.LosslessFactory;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.MockMvc;

import javax.crypto.spec.SecretKeySpec;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Date;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Tests the controller + service + parser together, with the Python AI service mocked out.
 */
@WebMvcTest(controllers = DocumentController.class,
        properties = "jwt.secret=" + DocumentControllerTest.TEST_SECRET)
@Import({DocumentAnalysisService.class, DocumentParser.class, DocumentAccessConfiguration.class})
class DocumentControllerTest {
    static final String TEST_SECRET = "test-only-signing-secret-with-at-least-32-bytes";

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AIServiceClient aiServiceClient;

    private static final String SAMPLE =
            "RENTAL AGREEMENT\n1. RENT\nThe Tenant shall pay Rs. 45,000 per month to the Landlord.\n";

    private String bearerToken(Instant expiresAt) {
        var key = new SecretKeySpec(TEST_SECRET.getBytes(StandardCharsets.UTF_8), "HmacSHA256");
        return "Bearer " + Jwts.builder()
                .setSubject("507f1f77bcf86cd799439011")
                .setExpiration(Date.from(expiresAt))
                .claim("type", "access")
                .signWith(key, SignatureAlgorithm.HS256)
                .compact();
    }

    private String bearerToken() {
        return bearerToken(Instant.now().plusSeconds(60));
    }

    @Test
    void healthEndpointWorks() throws Exception {
        mockMvc.perform(get("/documents/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("healthy"));
    }

    @Test
    void requiresAccessTokenForAnalysis() throws Exception {
        MockMultipartFile file = new MockMultipartFile("file", "lease.txt", "text/plain",
                SAMPLE.getBytes(StandardCharsets.UTF_8));
        mockMvc.perform(multipart("/documents/analyze").file(file))
                .andExpect(status().isUnauthorized())
                .andExpect(header().string(HttpHeaders.WWW_AUTHENTICATE, "Bearer"));
        mockMvc.perform(multipart("/documents/analyze").file(file)
                        .header(HttpHeaders.AUTHORIZATION, bearerToken(Instant.now().minusSeconds(60))))
                .andExpect(status().isUnauthorized());
        verifyNoInteractions(aiServiceClient);
    }

    @Test
    void rejectsUnsupportedFileType() throws Exception {
        MockMultipartFile file = new MockMultipartFile("file", "contract.exe", "application/octet-stream", new byte[]{1, 2, 3});
        mockMvc.perform(multipart("/documents/analyze").file(file)
                        .header(HttpHeaders.AUTHORIZATION, bearerToken()))
                .andExpect(status().isBadRequest());
    }

    @Test
    void rejectsEmptyFile() throws Exception {
        MockMultipartFile file = new MockMultipartFile("file", "empty.txt", "text/plain", new byte[0]);
        mockMvc.perform(multipart("/documents/analyze").file(file)
                        .header(HttpHeaders.AUTHORIZATION, bearerToken()))
                .andExpect(status().isBadRequest());
    }

    @Test
    void imageOnlyPdfReturnsHelpfulError() throws Exception {
        byte[] pdf;
        try (PDDocument document = new PDDocument(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            PDPage page = new PDPage();
            document.addPage(page);
            try (PDPageContentStream content = new PDPageContentStream(document, page)) {
                var image = LosslessFactory.createFromImage(document, new BufferedImage(5, 5, BufferedImage.TYPE_INT_RGB));
                content.drawImage(image, 30, 30);
            }
            document.save(output);
            pdf = output.toByteArray();
        }
        MockMultipartFile file = new MockMultipartFile("file", "scan.pdf", "application/pdf", pdf);
        mockMvc.perform(multipart("/documents/analyze").file(file)
                        .header(HttpHeaders.AUTHORIZATION, bearerToken()))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.error").value("This PDF has no readable text. Upload a text-based PDF, DOCX or TXT file."));
        verifyNoInteractions(aiServiceClient);
    }

    @Test
    void analyzesTxtFileAndMapsAiResponse() throws Exception {
        when(aiServiceClient.analyzeDocument(anyString())).thenReturn(Map.of(
                "summary", "A rental agreement.",
                "analysis_mode", "rule_based_fallback",
                "key_clauses", List.of(Map.of("type", "payment terms", "section", "1. RENT",
                        "confidence", 0.95, "is_risky", false)),
                "risks", List.of(Map.of("type", "financial_risk", "severity_level", "medium",
                        "risk_title", "Payment obligation")),
                "pros", List.of("ok"),
                "cons", List.of("not ok")
        ));

        MockMultipartFile file = new MockMultipartFile("file", "lease.txt", "text/plain",
                SAMPLE.getBytes(StandardCharsets.UTF_8));

        mockMvc.perform(multipart("/documents/analyze").file(file)
                        .header(HttpHeaders.AUTHORIZATION, bearerToken()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("completed"))
                .andExpect(jsonPath("$.summary").value("A rental agreement."))
                .andExpect(jsonPath("$.analysis_mode").value("rule_based_fallback"))
                .andExpect(jsonPath("$.key_clauses[0].type").value("payment terms"))
                .andExpect(jsonPath("$.risks[0].severity_level").value("medium"))
                .andExpect(jsonPath("$.document_length").value(SAMPLE.length()));
    }

    @Test
    void aiServiceErrorBecomes500() throws Exception {
        when(aiServiceClient.analyzeDocument(anyString()))
                .thenReturn(Map.of("error", "Failed to connect to AI service: Connection refused"));

        MockMultipartFile file = new MockMultipartFile("file", "lease.txt", "text/plain",
                SAMPLE.getBytes(StandardCharsets.UTF_8));

        mockMvc.perform(multipart("/documents/analyze").file(file)
                        .header(HttpHeaders.AUTHORIZATION, bearerToken()))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.status").value("failed"));
    }
}
