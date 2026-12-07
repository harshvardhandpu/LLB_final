package com.legalanalyzer.config;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jws;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.JwtParser;
import io.jsonwebtoken.Jwts;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.bson.types.ObjectId;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.web.cors.CorsUtils;
import org.springframework.web.servlet.HandlerInterceptor;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import javax.crypto.spec.SecretKeySpec;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

@Configuration(proxyBeanMethods = false)
public class DocumentAccessConfiguration implements WebMvcConfigurer {
    private final JwtParser jwtParser;

    public DocumentAccessConfiguration(@Value("${jwt.secret}") String secret) {
        byte[] key = secret.getBytes(StandardCharsets.UTF_8);
        if (secret.isBlank() || key.length < 32) {
            throw new IllegalStateException("JWT_SECRET_KEY must contain at least 32 UTF-8 bytes");
        }
        jwtParser = Jwts.parserBuilder()
                .setSigningKey(new SecretKeySpec(key, "HmacSHA256"))
                .require("type", "access")
                .build();
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(new HandlerInterceptor() {
            @Override
            public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler)
                    throws IOException {
                if (CorsUtils.isPreFlightRequest(request) || hasAccessToken(request)) {
                    return true;
                }
                response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
                response.setHeader(HttpHeaders.WWW_AUTHENTICATE, "Bearer");
                response.setContentType(MediaType.APPLICATION_JSON_VALUE);
                response.getWriter().write("{\"error\":\"Sign in to analyze documents.\"}");
                return false;
            }
        }).addPathPatterns("/documents/**")
                .excludePathPatterns("/documents/health", "/documents/docs");
    }

    private boolean hasAccessToken(HttpServletRequest request) {
        String authorization = request.getHeader(HttpHeaders.AUTHORIZATION);
        if (authorization == null || !authorization.regionMatches(true, 0, "Bearer ", 0, 7)) {
            return false;
        }
        try {
            Jws<Claims> token = jwtParser.parseClaimsJws(authorization.substring(7));
            String subject = token.getBody().getSubject();
            return "HS256".equals(token.getHeader().getAlgorithm())
                    && token.getBody().getExpiration() != null
                    && subject != null && ObjectId.isValid(subject);
        } catch (JwtException | IllegalArgumentException exception) {
            return false;
        }
    }
}
