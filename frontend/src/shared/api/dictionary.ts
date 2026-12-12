import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request, requestDelete, requestGet, requestPut } from "./axios";

export const DICTIONARY_LANGUAGE_ID = 1;

export type DictionaryEntryPayload = {
  word: string;
  translation: string;
  definition: string;
  languageId: number;
};

export type DictionaryEntry = DictionaryEntryPayload & {
  id: number;
  userId: number;
  createdAt: string;
};

type DictionaryLookup = {
  word: string;
  lemma: string;
  translations: string[];
  translation: string | null;
  definition: string | null;
  languageId: number;
};

export const lookupDictionaryWord = (word: string, signal: AbortSignal) =>
  request<DictionaryLookup>("/dictionary/lookup", { word }, { signal });

const dictionaryQueryKey = ["dictionary", "entries"] as const;

const fetchDictionaryEntries = () =>
  requestGet<DictionaryEntry[]>("/dictionary");

const createDictionaryEntry = (payload: DictionaryEntryPayload) =>
  request<DictionaryEntry>("/dictionary", payload);

const updateDictionaryEntry = ({
  id,
  payload,
}: {
  id: number;
  payload: DictionaryEntryPayload;
}) => requestPut<DictionaryEntry>(`/dictionary/${id}`, payload);

const removeDictionaryEntry = (id: number) =>
  requestDelete(`/dictionary/${id}`);

export const useDictionaryEntriesQuery = () =>
  useQuery({
    queryKey: dictionaryQueryKey,
    queryFn: fetchDictionaryEntries,
  });

const useInvalidateDictionary = () => {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: dictionaryQueryKey });
  };
};

export const useCreateDictionaryEntryMutation = () => {
  const invalidate = useInvalidateDictionary();
  return useMutation({
    mutationFn: createDictionaryEntry,
    onSuccess: invalidate,
  });
};

export const useUpdateDictionaryEntryMutation = () => {
  const invalidate = useInvalidateDictionary();
  return useMutation({
    mutationFn: updateDictionaryEntry,
    onSuccess: invalidate,
  });
};

export const useDeleteDictionaryEntryMutation = () => {
  const invalidate = useInvalidateDictionary();
  return useMutation({
    mutationFn: removeDictionaryEntry,
    onSuccess: invalidate,
  });
};
