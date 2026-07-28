import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FaArrowLeft, FaVolumeUp } from 'react-icons/fa';
import { Button } from "@/components/ui/button";
import { vowels, consonants, combinations} from '@/alphabetData';

const TABS = [
    { id: 'vowels', label: 'Vowels', items: vowels },
    { id: 'consonants', label: 'Consonants', items: consonants },
    { id: 'combinations', label: 'Combinations', items: combinations },

];

const speak = (text) => {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = 'es-ES';
    utterance.rate = 0.85;
    window.speechSynthesis.speak(utterance);
};

function MouthPlaceholder() {
    return (
        <svg viewBox="0 0 100 100" className="w-16 h-16 opacity-30" fill="none" xmlns="http://www.w3.org/2000/svg">
            <ellipse cx="50" cy="50" rx="35" ry="22" stroke="var(--brand-gold)" strokeWidth="4" />
            <path d="M20 50 Q50 65 80 50" stroke="var(--brand-gold)" strokeWidth="4" strokeLinecap="round" />
        </svg>
    );
}

function MouthTile({ item }) {
    const [gifFailed, setGifFailed] = useState(false);

    return (
        <div className="flex flex-col items-center gap-4 p-6 rounded-[35px] border-2 bg-[var(--bg-main)] border-[var(--border-color)] transition-all hover:border-[var(--brand-gold)]">
            <div className="w-full aspect-square rounded-[25px] overflow-hidden border border-[var(--border-color)] bg-black/20 flex items-center justify-center">
                {!gifFailed ? (
                    <img
                        src={`/mouth-gifs/${item.value}.gif`}
                        alt={`Mouth position for ${item.value}`}
                        className="w-full h-full object-cover"
                        onError={() => setGifFailed(true)}
                    />
                ) : (
                    <div className="flex flex-col items-center justify-center text-center px-4 gap-2">
                        <MouthPlaceholder />
                        <span className="text-[9px] font-black uppercase tracking-widest text-[var(--text-muted)] opacity-70">
                            GIF Coming Soon
                        </span>
                    </div>
                )}
            </div>


            {/*<span className="text-2xl font-black uppercase tracking-tight text-[var(--text-main)]">
                {item.value}
            </span>*/}

            <div className="flex flex-col items-center gap-1">
                <span className="text-2xl font-black uppercase tracking-tight text-[var(--text-main)]">
                    {item.value}
                </span>
                <span className="text-xs font-semibold text-[var(--text-muted)] opacity-70">
                    ({item.phonetic})
                </span>
            </div>

            <Button
                onClick={() => speak(item.value)}
                className="h-12 w-12 rounded-full bg-[var(--brand-gold)] text-black hover:scale-110 active:scale-95 transition-all shadow-lg p-0"
            >
                <FaVolumeUp size={16} />
            </Button>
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
            <main className="relative z-10 w-full max-w-6xl flex flex-col items-center">
                <div className="w-full mb-10 px-4 flex flex-col md:flex-row items-center justify-between gap-6">
                    <div className="flex-1">
                        <span className="text-[var(--brand-gold)] text-[20px] font-black uppercase tracking-[0.4em] mb-2 block opacity-70">
                            Training Module
                        </span>
                        <h1 className="text-4xl md:text-3xl font-black text-[var(--text-main)] tracking-tighter leading-tight">
                            Alphabet & Mouth Positions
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

                    <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-6">
                        {activeItems.map((item) => (
                            <MouthTile key={item.value} item={item} />
                        ))}
                    </div>
                </div>

                <div className="w-full max-w-4xl mt-16 flex justify-start items-center px-4 pb-12">
                    <Button variant="ghost" onClick={() => navigate('/lessons')} className="text-[var(--text-muted)] font-black uppercase text-[10px] tracking-[0.2em]">
                        <FaArrowLeft className="mr-4" /> Back to Lessons
                    </Button>
                </div>
            </main>
        </div>
    );
};

export default AlphabetLesson;
