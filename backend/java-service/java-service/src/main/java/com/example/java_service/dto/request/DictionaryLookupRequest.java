package com.example.java_service.dto.request;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import lombok.Data;

@Data
public class DictionaryLookupRequest {

    @NotBlank
    @Pattern(
        regexp = "^[a-zA-Z]+$",
        message = "Можно искать только одно английское слово"
    )
    private String word;
}
