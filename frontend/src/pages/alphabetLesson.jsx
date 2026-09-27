import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FaArrowLeft, FaVolumeUp, FaChevronDown } from 'react-icons/fa';
import { Button } from "@/components/ui/button";
import { vowels, consonants, specialSounds} from '@/alphabetData';

const TABS = [
    { id: 'vowels', label: 'Vowels', items: vowels },
    { id: 'consonants', label: 'Consonants', items: consonants },
    { id: 'special-sounds', label: 'Special Sounds', items: specialSounds },

];

const speak = (text) => {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = 'es-ES';
    utterance.rate = 0.85;
    window.speechSynthesis.speak(utterance);
};

function AlphabetCard({ item }) {
    const [detailsOpen, setDetailsOpen] = useState(false);

    return (
        <div className="flex flex-col gap-1 p-6 rounded-[28px] border-2 bg-[var(--bg-main)] border-[var(--border-color)] transition-all hover:border-[var(--brand-gold)]">
            <div className="flex items-center justify-between gap-4 mb-3">
                <div className="flex items-baseline gap-3">
                    <span className="text-4xl font-black uppercase tracking-tight text-[var(--text-main)]">
                        {item.value}
                    </span>
                    <span className="text-sm font-semibold text-[var(--text-muted)] opacity-70">
                        ({item.phonetic})
                    </span>
                </div>
                <Button
                    onClick={() => speak(item.value)}
                    className="h-10 w-10 rounded-full bg-[var(--brand-gold)] text-black hover:scale-110 active:scale-95 transition-all shadow-lg p-0 shrink-0"
                >
                    <FaVolumeUp size={14} />
                </Button>
            </div>

            {item.example && (
                <>
                    <p className="text-[10px] font-black uppercase tracking-[0.1em] text-[var(--text-muted)] opacity-70 mb-2">
                        Now say it
                    </p>
                    <button
                        onClick={() => speak(item.example)}
                        className="self-start inline-flex items-center gap-2 rounded-full bg-[var(--brand-gold)]/10 border border-[var(--brand-gold)]/35 pl-2.5 pr-3.5 py-1.5 text-[var(--brand-gold)] font-bold text-sm hover:bg-[var(--brand-gold)]/20 active:scale-95 transition-all"
                    >
                        <FaVolumeUp size={11} />
                        {item.example}
                        <span className="font-normal lowercase text-[var(--text-muted)] opacity-70">tap to hear</span>
                    </button>
                </>
            )}

            {(item.mouthPosition || item.pronunciation) && (
                <button
                    onClick={() => setDetailsOpen((open) => !open)}
                    className="mt-4 pt-3 border-t border-[var(--border-color)] flex items-center justify-between text-[var(--text-muted)] hover:text-[var(--brand-gold)] font-black uppercase text-[11px] tracking-widest transition-colors"
                >
                    How to say it
                    <FaChevronDown size={10} className={`transition-transform ${detailsOpen ? 'rotate-180 text-[var(--brand-gold)]' : ''}`} />
                </button>
            )}

            {detailsOpen && (
                <div className="flex flex-col gap-3 pt-3">
                    {item.mouthPosition && (
                        <p className="text-sm text-[var(--text-main)] leading-relaxed">
                            <span className="font-black uppercase text-xs tracking-widest text-[var(--brand-gold)]">Mouth Position: </span>
                            {item.mouthPosition}
                        </p>
                    )}
                    {item.pronunciation && (
                        <p className="text-sm text-[var(--text-main)] leading-relaxed">
                            <span className="font-black uppercase text-xs tracking-widest text-[var(--brand-gold)]">Pronunciation: </span>
                            {item.pronunciation}
                        </p>
                    )}
                </div>
            )}
        </div>
    );
}

const AlphabetLesson = () => {
    const navigate = useNavigate();
    const [activeTab, setActiveTab] = useState('vowels');

    const activeItems = TABS.find((tab) => tab.id === activeTab)?.items || [];

    return (
        <div className="flex flex-col items-center min-h-screen p-6 relative bg-[var(--bg-main)] transition-all duration-500 overflow-x-hidden">
            <div className="absolute top-[-5%] right-[-10%] w-[400px] h-[400px] blur-[150px] rounded-full opacity-10 bg-[var(--brand-gold)] pointer-events-none" />
            <main className="relative z-10 w-full max-w-[1600px] flex flex-col items-center">
                <div className="w-full mb-10 px-4 flex flex-col md:flex-row items-center justify-between gap-6">
                    <div className="flex-1">
                        <span className="text-[var(--brand-gold)] text-[20px] font-black uppercase tracking-[0.4em] mb-2 block opacity-70">
                            Practice Module
                        </span>
                        <h1 className="text-4xl md:text-3xl font-black text-[var(--text-main)] tracking-tighter leading-tight">
                            Alphabet & Pronunciation
                        </h1>
                    </div>
                </div>

                <div className="w-full rounded-[60px] p-8 md:p-16 border-2 bg-[var(--bg-card)] border-[var(--border-color)] shadow-2xl">
                    <div className="flex flex-wrap justify-center gap-4 mb-12">
                        {TABS.map((tab) => (
                            <button
                                key={tab.id}
                                onClick={() => setActiveTab(tab.id)}
                                className={`px-8 py-3 rounded-full font-black uppercase text-xs tracking-widest transition-all ${
                                    activeTab === tab.id
                                        ? 'bg-[var(--brand-gold)] text-black'
                                        : 'bg-[var(--bg-main)] text-[var(--text-main)] border-2 border-[var(--border-color)]'
                                }`}
                            >
                                {tab.label}
                            </button>
                        ))}
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-6">
                        {activeItems.map((item) => (
                            <AlphabetCard key={item.value} item={item} />
                        ))}
                    </div>
                </div>

                
            </main>
        </div>
    );
};

export default AlphabetLesson;
