package com.example.java_service.repository;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import com.example.java_service.entity.FreeDictEntry;

@Repository
public interface FreeDictEntryRepository extends JpaRepository<FreeDictEntry, Long> {

    List<FreeDictEntry> findAllByLemmaIgnoreCaseOrderByIdAsc(String lemma);
}
