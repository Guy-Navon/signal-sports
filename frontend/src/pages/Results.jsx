import React, { useCallback } from "react";
import { useApp } from "@/context/AppContext";
import { getMeResultsGameDetail, getResultsGameDetail } from "@/api/client";
import ResultsBoard from "@/components/results/ResultsBoard";
import { track } from "@/analytics/tracker";

export default function Results() {
  const { resultsGames, resultsTeamGames, resultsFollowedTeamIds, resultsHasPreferences, resultsLoading, resultsError, refreshResults,
    isBackendMode, consumerSession, qaSurfaceAllowed, activeProfileId, activeProfile } = useApp();
  const detail = useCallback((gameId) => {
    if (!isBackendMode) return Promise.reject(new Error("detail unavailable offline"));
    track("results_game", { props: { game: String(gameId) } });
    return consumerSession && !qaSurfaceAllowed ? getMeResultsGameDetail(gameId) : getResultsGameDetail(activeProfileId, gameId);
  }, [isBackendMode, consumerSession, qaSurfaceAllowed, activeProfileId]);
  // A QA identity change unmounts its popup, so another profile cannot retain it.
  return <ResultsBoard key={activeProfileId} profile={activeProfile} games={resultsGames || []} hasPreferences={resultsHasPreferences}
    teamGames={resultsTeamGames} followedTeamIds={resultsFollowedTeamIds}
    loading={resultsLoading} error={resultsError} onRetry={refreshResults} getDetail={detail} />;
}
