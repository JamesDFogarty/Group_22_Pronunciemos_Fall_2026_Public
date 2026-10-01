import api from "./api.js";
export async function fetchData(uid) {
  let result;
  try {
    result = await api.get("/getUserStatistics", {params: {uid}});
  } catch (error) {
    if (error.response?.status !== 404) throw error;
    await api.post("/setUserStatistics", {id: uid});
    result = await api.get("/getUserStatistics", {params: {uid}});
  }
  const s = result.data.user_stats;
  return { accuracyRate: Number(s.accuracy_rate) || 0, comboCount: Number(s.combo_count) || 0,
    practiceSessions: Number(s.practice_sessions) || 0, studyStreak: Number(s.study_streak) || 0,
    lastLogin: s.last_login, achievements: s.achievements || {}, activities: s.activities || [],
    completedCombos: s.completed_combos || [], completedTopics: s.completed_topics || {} };
}
