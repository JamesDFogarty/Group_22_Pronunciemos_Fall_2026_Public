import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { onAuthStateChanged } from "firebase/auth";
import { auth } from "./firebase.js";
import { queryClient } from "./queryClient.jsx";
import { clearUserSession } from "./apiSecurity.js";

const ProfileContext = createContext();
const emptyProfile = () => ({ accuracyRate: 0, comboCount: 0, practiceSessions: 0, studyStreak: 0,
  lastLogin: 0, achievements: {}, activities: [], completedCombos: [], completedTopics: {}, photoURL: null });

export const ProfileProvider = ({ children }) => {
  const [ownedProfile, updateProfile] = useState({ uid: null, data: emptyProfile() });
  const currentUid = useRef(null);
  useEffect(() => onAuthStateChanged(auth, (user) => {
    const uid = user?.uid ?? null;
    if (currentUid.current !== uid) {
      currentUid.current = uid;
      clearUserSession(queryClient, localStorage);
      updateProfile({ uid, data: { ...emptyProfile(), photoURL: user?.photoURL ?? null } });
    }
  }), []);

  const setProfile = useCallback((next, uid) => {
    if (!uid || uid !== auth.currentUser?.uid || uid !== currentUid.current) return;
    updateProfile((previous) => {
      if (uid !== auth.currentUser?.uid || uid !== currentUid.current) return previous;
      const data = typeof next === "function" ? next(previous.data) : next;
      return { uid, data: { ...data, photoURL: data.photoURL ?? auth.currentUser.photoURL ?? null } };
    });
  }, []);

  // Check the live Firebase account as well as state so old data cannot flash on an account switch.
  const profile = ownedProfile.uid === auth.currentUser?.uid ? ownedProfile.data : emptyProfile();
  return <ProfileContext.Provider value={{ profile, setProfile }}>{children}</ProfileContext.Provider>;
};

export const useProfile = () => useContext(ProfileContext);
