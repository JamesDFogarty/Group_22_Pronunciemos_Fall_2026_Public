import React, { useState } from 'react';
import { Menu, X } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { auth } from "@/firebase";
import { signOut } from "firebase/auth";
import { toast } from "sonner";
import { clearUserSession } from "../apiSecurity.js";
import { sessionScope } from "../api.js";
import { queryClient } from "../queryClient.jsx";
import LOGO from '@/assets/images/LOGO.png';

function Navbar() {
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleLogout = async () => {
    try {
      sessionScope.cancel();
      clearUserSession(queryClient, localStorage);
      localStorage.removeItem("theme");
      localStorage.removeItem("app-brand-color");
      localStorage.removeItem("app-font");
      localStorage.removeItem("app-text-color");
      localStorage.removeItem("app-font-size");

      window.dispatchEvent(new Event("theme-update"));

      await signOut(auth);

    } catch {
      toast.error("Couldn't sign out. Please try again.");
    }
  };

  const isActive = (path) => location.pathname === path;

  const links = [
    { name: 'Dashboard', path: '/dashboard' },
    { name: 'Practice', path: '/alphabetLesson' },
    { name: 'Lessons', path: '/lessons' },
    { name: 'Settings', path: '/settings' },
    { name: 'Profile', path: '/profile' },
  ];

  return (
    <>
      <nav
        className="w-full h-24 px-6 md:px-16 flex items-center justify-between transition-all duration-500 sticky top-0 z-50 border-b"
        style={{
          backgroundColor: "var(--bg-card)",
          borderColor: "var(--border-color)",
          color: "var(--text-main)",
          boxShadow: "none",
          opacity: 1
        }}
      >
        <div className="flex items-center gap-4">
          <Link
            to="/dashboard"
            className="flex items-center hover:scale-105 transition-transform"
          >
            <img
              src={LOGO}
              alt="Logo"
              className="h-14 w-auto object-contain"
            />
          </Link>
        </div>

        {/* Desktop Navigation */}
        <div className="hidden md:flex items-center gap-12">
          {links.map((link) => (
            <Link
              key={link.path}
              to={link.path}
              className="text-lg font-black tracking-tighter transition-all hover:opacity-70 relative pb-1"
              style={{
                color: isActive(link.path)
                  ? "var(--brand-gold)"
                  : "var(--text-main)"
              }}
            >
              {link.name}

              {isActive(link.path) && (
                <span
                  className="absolute bottom-[-4px] left-0 w-full h-[3px] rounded-full"
                  style={{ backgroundColor: "var(--brand-gold)" }}
                />
              )}
            </Link>
          ))}
        </div>

        {/* Desktop Logout */}
        <div className="hidden md:flex items-center">
          <Button
            onClick={handleLogout}
            className="rounded-full px-8 py-6 font-black text-xs uppercase tracking-widest transition-all active:scale-95 border-none shadow-none"
            style={{
              backgroundColor: "var(--brand-gold)",
              color: "#000000"
            }}
          >
            Log Out
          </Button>
        </div>

        {/* Mobile Menu Button */}
        <button
          onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
          className="md:hidden flex items-center justify-center w-12 h-12 rounded-full transition-all"
          style={{
            backgroundColor: "var(--brand-gold)",
            color: "#000000"
          }}
          aria-label="Open navigation menu"
        >
          {mobileMenuOpen ? <X size={24} /> : <Menu size={24} />}
        </button>
      </nav>

      {/* Mobile Navigation Menu */}
      {mobileMenuOpen && (
        <div
          className="md:hidden sticky top-24 z-40 w-full border-b px-6 py-6"
          style={{
            backgroundColor: "var(--bg-card)",
            borderColor: "var(--border-color)"
          }}
        >
          <div className="flex flex-col gap-2">
            {links.map((link) => (
              <Link
                key={link.path}
                to={link.path}
                onClick={() => setMobileMenuOpen(false)}
                className="text-lg font-black py-2.5 px-4 rounded-xl transition-all"
                style={{
                  color: isActive(link.path)
                    ? "var(--brand-gold)"
                    : "var(--text-main)"
                }}
              >
                {link.name}
              </Link>
            ))}

            <Button
              onClick={handleLogout}
              className="mt-2 rounded-full py-6 font-black text-xs uppercase tracking-widest"
              style={{
                backgroundColor: "var(--brand-gold)",
                color: "#000000"
              }}
            >
              Log Out
            </Button>
          </div>
        </div>
      )}
    </>
  );
}

export default Navbar;
