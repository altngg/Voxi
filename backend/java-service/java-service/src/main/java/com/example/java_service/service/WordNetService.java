package com.example.java_service.service;

import java.util.List;
import java.util.Optional;

import org.springframework.stereotype.Service;

import jakarta.annotation.PostConstruct;
import lombok.extern.slf4j.Slf4j;
import net.sf.extjwnl.JWNLException;
import net.sf.extjwnl.data.IndexWord;
import net.sf.extjwnl.data.POS;
import net.sf.extjwnl.data.Synset;
import net.sf.extjwnl.dictionary.Dictionary;

@Service
@Slf4j
public class WordNetService {

    private Dictionary dictionary;

    @PostConstruct
    public void initialize() {
        try {
            dictionary = Dictionary.getDefaultResourceInstance();
            log.info("WordNet 3.1 initialized");
        } catch (JWNLException e) {
            throw new IllegalStateException("Could not initialize WordNet 3.1", e);
        }
    }

    public Optional<WordNetResult> findWord(String word) {
        String normalizedWord = word.toLowerCase().trim();

        List<POS> positions = List.of(
                POS.VERB,
                POS.NOUN,
                POS.ADJECTIVE,
                POS.ADVERB
        );

        for (POS pos : positions) {
            try {
                IndexWord indexWord = dictionary.lookupIndexWord(pos, normalizedWord);

                if (indexWord == null) {
                    indexWord = dictionary.getMorphologicalProcessor()
                            .lookupBaseForm(pos, normalizedWord);
                }

                if (indexWord == null || indexWord.getSenses().isEmpty()) {
                    continue;
                }

                Synset firstSense = indexWord.getSenses().get(0);

                return Optional.of(new WordNetResult(
                        indexWord.getLemma(),
                        firstSense.getGloss()
                ));
            } catch (JWNLException e) {
                log.warn("WordNet lookup failed for word: {}", normalizedWord, e);
            }
        }

        return Optional.empty();
    }

    public record WordNetResult(String lemma, String definition) {
    }
}
