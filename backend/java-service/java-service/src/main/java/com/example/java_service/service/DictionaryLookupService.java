package com.example.java_service.service;

import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.example.java_service.dto.response.DictionaryLookupResponse;
import com.example.java_service.repository.FreeDictEntryRepository;

import lombok.RequiredArgsConstructor;

@Service
@RequiredArgsConstructor
public class DictionaryLookupService {

    private final WordNetService wordNetService;
    private final FreeDictEntryRepository freeDictEntryRepository;

    @Transactional(readOnly = true)
    public DictionaryLookupResponse lookup(String word) {
        String normalizedWord = word.toLowerCase().trim();

        WordNetService.WordNetResult wordNetResult =
                wordNetService.findWord(normalizedWord).orElse(null);

        String lemma = wordNetResult != null
                ? wordNetResult.lemma()
                : normalizedWord;

        List<String> translations = freeDictEntryRepository
                .findAllByLemmaIgnoreCaseOrderByIdAsc(lemma)
                .stream()
                .map(entry -> entry.getTranslation())
                .filter(translation -> translation != null && !translation.isBlank())
                .distinct()
                .toList();

        String definition = wordNetResult != null
                ? wordNetResult.definition()
                : null;

        return DictionaryLookupResponse.builder()
                .word(normalizedWord)
                .lemma(lemma)
                .translations(translations)
                .translation(translations.isEmpty() ? null : translations.get(0))
                .definition(definition)
                .languageId(1L)
                .build();
    }
}
