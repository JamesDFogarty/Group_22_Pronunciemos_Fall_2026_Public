import { createContext, useContext, useState, useCallback } from "react";
import { queryClient } from "./queryClient";
import { auth } from "./firebase";

const ProfileContext = createContext();
const emptyProfile = () => ({ accuracyRate: 0, comboCount: 0, practiceSessions: 0,
  studyStreak: 0, lastLogin: 0, achievements: {}, activities: [], completedCombos: [],
  completedTopics: {}, photoURL: null });

export const ProfileProvider = ({children}) => {
  const [profile, setState] = useState(emptyProfile);
  const setProfile = useCallback((next, uid) => {
    // Old requests must not write another account's state after an account switch.
    if (!uid || uid !== auth.currentUser?.uid) return;
    setState(next);
    queryClient.setQueryData(['profile', uid], next);
  }, []);
  return <ProfileContext.Provider value={{profile, setProfile}}>{children}</ProfileContext.Provider>;
};
export const useProfile = () => useContext(ProfileContext);
