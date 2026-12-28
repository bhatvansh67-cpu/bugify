"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Repository } from "@/lib/types";

interface RepoContextValue {
  repositories: Repository[];
  selectedRepo: Repository | null;
  selectedBranch: string;
  loading: boolean;
  error: string | null;
  setSelectedRepoId: (id: string) => void;
  setSelectedBranch: (branch: string) => void;
  refreshRepositories: () => Promise<void>;
}

const RepoContext = createContext<RepoContextValue>({
  repositories: [],
  selectedRepo: null,
  selectedBranch: "",
  loading: true,
  error: null,
  setSelectedRepoId: () => {},
  setSelectedBranch: () => {},
  refreshRepositories: async () => {},
});

export function RepoProvider({ children }: { children: React.ReactNode }) {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedRepoId, setSelectedRepoIdState] = useState<string>("");
  const [selectedBranch, setSelectedBranch] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refreshRepositories = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listRepositories();
      setRepositories(data.items);
      if (data.items.length > 0) {
        const stored = typeof window !== "undefined" ? window.localStorage.getItem("bugify_repo_id") : null;
        const match = data.items.find((r) => r.id === (selectedRepoId || stored)) || data.items[0];
        setSelectedRepoIdState(match.id);
        setSelectedBranch((prev) => prev || match.default_branch);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect to backend API.");
    } finally {
      setLoading(false);
    }
  }, [selectedRepoId]);

  useEffect(() => {
    void refreshRepositories();
  }, [refreshRepositories]);

  const setSelectedRepoId = useCallback(
    (id: string) => {
      setSelectedRepoIdState(id);
      if (typeof window !== "undefined") window.localStorage.setItem("bugify_repo_id", id);
      const repo = repositories.find((r) => r.id === id);
      if (repo) setSelectedBranch(repo.default_branch);
    },
    [repositories]
  );

  const selectedRepo = repositories.find((r) => r.id === selectedRepoId) || repositories[0] || null;

  return (
    <RepoContext.Provider
      value={{
        repositories,
        selectedRepo,
        selectedBranch,
        loading,
        error,
        setSelectedRepoId,
        setSelectedBranch,
        refreshRepositories,
      }}
    >
      {children}
    </RepoContext.Provider>
  );
}

export function useRepo() {
  return useContext(RepoContext);
}
