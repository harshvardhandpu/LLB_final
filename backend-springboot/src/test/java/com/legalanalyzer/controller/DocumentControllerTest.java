package com.legalanalyzer.controller;

import com.legalanalyzer.service.DocumentAnalysisService;
import com.legalanalyzer.util.AIServiceClient;
import com.legalanalyzer.util.DocumentParser;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.MockMvc;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;

import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Tests the controller + service + parser together, with the Python AI service mocked out.
 */
@WebMvcTest(DocumentController.class)
@Import({DocumentAnalysisService.class, DocumentParser.class})
class DocumentControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private AIServiceClient aiServiceClient;

    private static final String SAMPLE =
            "RENTAL AGREEMENT\n1. RENT\nThe Tenant shall pay Rs. 45,000 per month to the Landlord.\n";

    @Test
    void healthEndpointWorks() throws Exception {
        mockMvc.perform(get("/documents/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("healthy"));
    }

    @Test
    void rejectsUnsupportedFileType() throws Exception {
        MockMultipartFile file = new MockMultipartFile("file", "contract.exe", "application/octet-stream", new byte[]{1, 2, 3});
        mockMvc.perform(multipart("/documents/analyze").file(file))
                .andExpect(status().isBadRequest());
    }

    @Test
    void rejectsEmptyFile() throws Exception {
        MockMultipartFile file = new MockMultipartFile("file", "empty.txt", "text/plain", new byte[0]);
        mockMvc.perform(multipart("/documents/analyze").file(file))
                .andExpect(status().isBadRequest());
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

        mockMvc.perform(multipart("/documents/analyze").file(file))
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

        mockMvc.perform(multipart("/documents/analyze").file(file))
                .andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.status").value("failed"));
    }
}
