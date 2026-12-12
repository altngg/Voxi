package com.example.java_service.service;

import com.example.java_service.repository.FreeDictEntryRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.CommandLineRunner;
import org.springframework.stereotype.Component;

import java.nio.file.Path;

@Component
@RequiredArgsConstructor
@Slf4j
public class FreeDictImportRunner implements CommandLineRunner {

    private final FreeDictImportService importService;
    private final FreeDictEntryRepository freeDictEntryRepository;

    @Value("${dictionary.freedict.import-on-startup:false}")
    private boolean importOnStartup;

    @Value("${dictionary.freedict.path}")
    private String dictionaryPath;

    @Override
    public void run(String... args) {
        if (!importOnStartup) {
            return;
        }

        long existingEntries = freeDictEntryRepository.count();

        if (existingEntries > 0) {
            log.info(
                    "FreeDict import skipped: database already contains {} records",
                    existingEntries
            );
            return;
        }

        log.info("Starting FreeDict import from {}", dictionaryPath);

        importService.importDictionary(Path.of(dictionaryPath));
    }
}
