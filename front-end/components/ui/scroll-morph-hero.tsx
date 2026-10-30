"use client";

import { useEffect, useRef } from "react";
import Image from "next/image";
import gsap from "gsap";
import { movieWallItems } from "@/lib/movie-wall-data";
import { tmdbImage } from "@/lib/media-api";
import styles from "./scroll-morph-hero.module.css";

/** Movie-poster interpretation of the scattered → circle → arc Scroll Morph Hero. */
export default function ScrollMorphHero({ onDone }: { onDone: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    const focused = document.activeElement as HTMLElement | null;
    element.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const reduced = () => {
      if (media.matches) onDone();
    };
    media.addEventListener("change", reduced);
    const context = gsap.context(() => {
      const cards = Array.from(element.querySelectorAll<HTMLElement>("[data-poster]"));
      const width = element.clientWidth,
        height = element.clientHeight;
      const radius = Math.min(width * 0.33, height * 0.34, 275);
      cards.forEach((card, index) => {
        const angle = (index / cards.length) * Math.PI * 2;
        gsap.set(card, {
          x: Math.cos(angle) * width * 0.56,
          y: Math.sin(angle) * height * 0.53,
          rotation: (index % 2 ? 1 : -1) * (15 + index * 3),
          opacity: 0,
          scale: 0.6,
        });
      });
      const timeline = gsap.timeline({ onComplete: onDone });
      timeline.to(cards, { opacity: 1, scale: 1, duration: 0.65, stagger: 0.035 }, 0);
      cards.forEach((card, index) => {
        const angle = (index / cards.length) * Math.PI * 2 - Math.PI / 2;
        timeline.to(
          card,
          {
            x: Math.cos(angle) * radius,
            y: Math.sin(angle) * radius,
            rotation: (angle * 180) / Math.PI + 90,
            duration: 1.45,
            ease: "power3.inOut",
          },
          0.35,
        );
        const arc = (index / (cards.length - 1) - 0.5) * Math.PI * 0.95;
        timeline.to(
          card,
          {
            x: Math.sin(arc) * Math.min(width * 0.43, 470),
            y: -Math.cos(arc) * Math.min(height * 0.3, 230) + height * 0.14,
            rotation: ((arc * 180) / Math.PI) * 0.65,
            scale: 0.9,
            duration: 1.25,
            ease: "power3.inOut",
          },
          2.25,
        );
      });
      timeline.fromTo(
        "[data-intro-title]",
        { opacity: 0, y: 12 },
        { opacity: 1, y: 0, duration: 0.7 },
        0.95,
      );
      timeline.to(
        "[data-intro-title]",
        { y: height * 0.29, duration: 1.25, ease: "power3.inOut" },
        2.25,
      );
      timeline.to(element, { opacity: 0, duration: 0.65 }, 4.6);
    }, element);
    return () => {
      context.revert();
      media.removeEventListener("change", reduced);
      element.close();
      document.body.style.overflow = overflow;
      focused?.focus({ preventScroll: true });
    };
  }, [onDone]);
  return (
    <dialog
      ref={dialog}
      className={styles.overlay}
      aria-labelledby="intro-title"
      onCancel={(event) => {
        event.preventDefault();
        onDone();
      }}
    >
      <div className={styles.glow} aria-hidden />
      <header className={styles.header}>
        <span>
          CineBox<span>.</span>
        </span>
      </header>
      <div className={styles.stage} aria-hidden>
        {movieWallItems.slice(0, 10).map((movie, index) => (
          <div data-poster key={movie.title} className={styles.poster}>
            <Image
              src={tmdbImage(movie.image, "w300") || movie.image}
              alt=""
              fill
              unoptimized
              sizes="(max-width:600px) 65px, 110px"
              loading={index < 4 ? "eager" : "lazy"}
            />
            <span>{movie.title}</span>
          </div>
        ))}
      </div>
      <div data-intro-title className={styles.title}>
        <p>A WORLD OF STORIES</p>
        <h1 id="intro-title">
          Your next
          <br />
          <em>great watch.</em>
        </h1>
        <span>Welcome to CineBox</span>
      </div>
      <footer className={styles.footer}>
        <span>FILMS · SERIES · YOUR PEOPLE</span>
        <div>
          <i />
        </div>
      </footer>
    </dialog>
  );
}
