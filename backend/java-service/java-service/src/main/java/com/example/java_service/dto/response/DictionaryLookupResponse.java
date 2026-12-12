package com.example.java_service.dto.response;

import java.util.List;

import lombok.Builder;
import lombok.Data;

@Data
@Builder
public class DictionaryLookupResponse {

    private String word;

    private String lemma;

    private List<String> translations;

    private String translation;

    private String definition;

    private Long languageId;
}
