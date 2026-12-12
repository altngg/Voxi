package com.example.java_service.service;

import com.example.java_service.entity.FreeDictEntry;
import com.example.java_service.repository.FreeDictEntryRepository;
import jakarta.persistence.EntityManager;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import javax.xml.stream.XMLInputFactory;
import javax.xml.stream.XMLStreamConstants;
import javax.xml.stream.XMLStreamReader;
import java.io.BufferedInputStream;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashSet;
import java.util.Set;

@Service
@RequiredArgsConstructor
@Slf4j
public class FreeDictImportService {

    private static final int BATCH_SIZE = 500;
    private static final String XML_NAMESPACE = "http://www.w3.org/XML/1998/namespace";

    private final EntityManager entityManager;
    private final FreeDictEntryRepository freeDictEntryRepository;

    @Transactional
    public void importDictionary(Path filePath) {
        if (!Files.exists(filePath)) {
            throw new IllegalStateException("FreeDict file not found: " + filePath);
        }

        freeDictEntryRepository.deleteAllInBatch();

        XMLInputFactory factory = XMLInputFactory.newFactory();
        factory.setProperty(XMLInputFactory.IS_NAMESPACE_AWARE, true);
        factory.setProperty(XMLInputFactory.SUPPORT_DTD, false);
        factory.setProperty("javax.xml.stream.isSupportingExternalEntities", false);

        int importedEntries = 0;
        int importedTranslations = 0;
        int pending = 0;

        try (InputStream input = new BufferedInputStream(Files.newInputStream(filePath))) {
            XMLStreamReader reader = factory.createXMLStreamReader(input);

            String lemma = null;
            StringBuilder text = new StringBuilder();
            StringBuilder orth = new StringBuilder();
            StringBuilder quote = new StringBuilder();
            StringBuilder definition = new StringBuilder();

            Set<String> translations = new LinkedHashSet<>();

            boolean insideEntry = false;
            boolean insideOrth = false;
            boolean insideTranslation = false;
            boolean insideQuote = false;
            boolean insideDefinition = false;

            while (reader.hasNext()) {
                int event = reader.next();

                if (event == XMLStreamConstants.START_ELEMENT) {
                    String element = reader.getLocalName();

                    if ("entry".equals(element)) {
                        insideEntry = true;
                        orth.setLength(0);
                        definition.setLength(0);
                        translations.clear();
                    } else if (insideEntry && "orth".equals(element)) {
                        insideOrth = true;
                    } else if (insideEntry && "cit".equals(element)) {
                        String type = reader.getAttributeValue(null, "type");
                        String language = reader.getAttributeValue(XML_NAMESPACE, "lang");

                        insideTranslation = "trans".equals(type) && "ru".equals(language);
                    } else if (insideEntry && "quote".equals(element) && insideTranslation) {
                        insideQuote = true;
                        quote.setLength(0);
                    } else if (insideEntry && "def".equals(element)) {
                        insideDefinition = true;
                        text.setLength(0);
                    }
                } else if (event == XMLStreamConstants.CHARACTERS
                        || event == XMLStreamConstants.CDATA) {
                    String value = reader.getText();

                    if (insideOrth) {
                        orth.append(value);
                    }

                    if (insideQuote) {
                        quote.append(value);
                    }

                    if (insideDefinition) {
                        text.append(value);
                    }
                } else if (event == XMLStreamConstants.END_ELEMENT) {
                    String element = reader.getLocalName();

                    if ("orth".equals(element)) {
                        insideOrth = false;
                    } else if ("quote".equals(element) && insideQuote) {
                        String translation = quote.toString().trim();

                        if (!translation.isBlank()) {
                            translations.add(translation);
                        }

                        insideQuote = false;
                    } else if ("cit".equals(element)) {
                        insideTranslation = false;
                    } else if ("def".equals(element)) {
                        String value = text.toString().trim();

                        if (!value.isBlank()) {
                            if (!definition.isEmpty()) {
                                definition.append("; ");
                            }

                            definition.append(value);
                        }

                        insideDefinition = false;
                    } else if ("entry".equals(element) && insideEntry) {
                        String word = orth.toString().trim().toLowerCase();

                        if (!word.isBlank() && !translations.isEmpty()) {
                            String gloss = definition.toString().trim();

                            for (String translation : translations) {
                                FreeDictEntry entry = FreeDictEntry.builder()
                                        .lemma(word)
                                        .translation(translation)
                                        .gloss(gloss.isBlank() ? null : gloss)
                                        .build();

                                entityManager.persist(entry);

                                importedTranslations++;
                                pending++;

                                if (pending >= BATCH_SIZE) {
                                    entityManager.flush();
                                    entityManager.clear();
                                    pending = 0;
                                }
                            }

                            importedEntries++;
                        }

                        insideEntry = false;

                        if (importedEntries % 5000 == 0 && importedEntries > 0) {
                            log.info(
                                    "FreeDict import progress: {} entries, {} translations",
                                    importedEntries,
                                    importedTranslations
                            );
                        }
                    }
                }
            }

            reader.close();

            entityManager.flush();
            entityManager.clear();

            log.info(
                    "FreeDict import completed: {} entries, {} translations",
                    importedEntries,
                    importedTranslations
            );

        } catch (Exception e) {
            throw new IllegalStateException("FreeDict import failed", e);
        }
    }
}
