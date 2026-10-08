import api from "./api.js";
import { loadOrCreateStatistics } from "./apiSecurity.js";

export const fetchData = async (uid, signal) => {
  const stats = await loadOrCreateStatistics(api, uid, signal);
  const data = stats?.user_stats;
  if (!data || typeof data !== "object") throw new Error("Statistics are temporarily unavailable.");
  return {
    accuracyRate: Number(data.accuracy_rate) || 0,
    comboCount: Number(data.combo_count) || 0,
    practiceSessions: Number(data.practice_sessions) || 0,
    studyStreak: Number(data.study_streak) || 0,
    lastLogin: data.last_login ?? 0,
    achievements: data.achievements ?? {},
    activities: data.activities ?? [],
    completedCombos: data.completed_combos ?? [],
    completedTopics: data.completed_topics ?? {},
    trophies: data.trophies ?? [],
  };
};
