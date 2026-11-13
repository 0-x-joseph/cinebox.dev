"use client";

import { gsap } from "gsap";
import Image from "next/image";
import Link from "@/components/ui/app-link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import type { MediaItem } from "@/lib/media-api";
import styles from "./movie-magic-bento.module.css";

const MOBILE_BREAKPOINT = 768;

type ParticleCardProps = {
  children: ReactNode;
  particleCount?: number;
  disableAnimations?: boolean;
};

function createParticle(x: number, y: number) {
  const particle = document.createElement("i");
  particle.className = styles.particle;
  particle.style.left = `${x}px`;
  particle.style.top = `${y}px`;
  return particle;
}

function ParticleCard({
  children,
  particleCount = 12,
  disableAnimations = false,
}: ParticleCardProps) {
  const cardRef = useRef<HTMLDivElement>(null);
  const particlesRef = useRef<HTMLElement[]>([]);
  const timeoutsRef = useRef<number[]>([]);
  const hoveredRef = useRef(false);

  const clearParticles = useCallback(() => {
    timeoutsRef.current.forEach(window.clearTimeout);
    timeoutsRef.current = [];
    particlesRef.current.forEach((particle) => {
      gsap.to(particle, {
        scale: 0,
        opacity: 0,
        duration: 0.25,
        onComplete: () => particle.remove(),
      });
    });
    particlesRef.current = [];
  }, []);

  useEffect(() => {
    const card = cardRef.current;
    if (!card || disableAnimations) return;

    const enter = () => {
      hoveredRef.current = true;
      const { width, height } = card.getBoundingClientRect();
      Array.from({ length: particleCount }).forEach((_, index) => {
        const timeout = window.setTimeout(() => {
          if (!hoveredRef.current) return;
          const particle = createParticle(Math.random() * width, Math.random() * height);
          card.appendChild(particle);
          particlesRef.current.push(particle);
          gsap.fromTo(
            particle,
            { scale: 0, opacity: 0 },
            { scale: 1, opacity: 1, duration: 0.3, ease: "back.out(1.7)" },
          );
          gsap.to(particle, {
            x: (Math.random() - 0.5) * 100,
            y: (Math.random() - 0.5) * 100,
            rotation: Math.random() * 360,
            duration: 2 + Math.random() * 2,
            repeat: -1,
            yoyo: true,
            ease: "none",
          });
          gsap.to(particle, {
            opacity: 0.3,
            duration: 1.5,
            repeat: -1,
            yoyo: true,
            ease: "power2.inOut",
          });
        }, index * 75);
        timeoutsRef.current.push(timeout);
      });
    };
    const leave = () => {
      hoveredRef.current = false;
      clearParticles();
      gsap.to(card, { rotateX: 0, rotateY: 0, x: 0, y: 0, duration: 0.3, ease: "power2.out" });
    };
    const move = (event: MouseEvent) => {
      const rect = card.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      const cx = rect.width / 2;
      const cy = rect.height / 2;
      gsap.to(card, {
        rotateX: ((y - cy) / cy) * -5,
        rotateY: ((x - cx) / cx) * 5,
        x: (x - cx) * 0.025,
        y: (y - cy) * 0.025,
        transformPerspective: 1000,
        duration: 0.18,
        ease: "power2.out",
      });
    };
    const click = (event: MouseEvent) => {
      const rect = card.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      const distance = Math.max(
        Math.hypot(x, y),
        Math.hypot(x - rect.width, y),
        Math.hypot(x, y - rect.height),
        Math.hypot(x - rect.width, y - rect.height),
      );
      const ripple = document.createElement("i");
      ripple.className = styles.ripple;
      Object.assign(ripple.style, {
        width: `${distance * 2}px`,
        height: `${distance * 2}px`,
        left: `${x - distance}px`,
        top: `${y - distance}px`,
      });
      card.appendChild(ripple);
      gsap.fromTo(
        ripple,
        { scale: 0, opacity: 1 },
        {
          scale: 1,
          opacity: 0,
          duration: 0.8,
          ease: "power2.out",
          onComplete: () => ripple.remove(),
        },
      );
    };

    card.addEventListener("mouseenter", enter);
    card.addEventListener("mouseleave", leave);
    card.addEventListener("mousemove", move);
    card.addEventListener("click", click);
    return () => {
      hoveredRef.current = false;
      card.removeEventListener("mouseenter", enter);
      card.removeEventListener("mouseleave", leave);
      card.removeEventListener("mousemove", move);
      card.removeEventListener("click", click);
      clearParticles();
    };
  }, [clearParticles, disableAnimations, particleCount]);

  return (
    <div ref={cardRef} data-magic-card className={styles.card}>
      {children}
    </div>
  );
}

function useMobile() {
  const [mobile, setMobile] = useState(false);
  useEffect(() => {
    const update = () =>
      setMobile(
        window.innerWidth <= MOBILE_BREAKPOINT ||
          window.matchMedia("(prefers-reduced-motion: reduce)").matches,
      );
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return mobile;
}

export function MovieMagicBento({ movies }: { movies: MediaItem[] }) {
  const sectionRef = useRef<HTMLDivElement>(null);
  const mobile = useMobile();

  useEffect(() => {
    if (mobile) return;
    const section = sectionRef.current;
    if (!section) return;
    const spotlight = document.createElement("div");
    spotlight.className = styles.spotlight;
    document.body.appendChild(spotlight);

    const move = (event: MouseEvent) => {
      const sectionRect = section.getBoundingClientRect();
      const inside =
        event.clientX >= sectionRect.left &&
        event.clientX <= sectionRect.right &&
        event.clientY >= sectionRect.top &&
        event.clientY <= sectionRect.bottom;
      const cards = section.querySelectorAll<HTMLElement>("[data-magic-card]");
      if (!inside) {
        gsap.to(spotlight, { opacity: 0, duration: 0.3 });
        cards.forEach((card) => card.style.setProperty("--glow-intensity", "0"));
        return;
      }

      let nearest = Number.POSITIVE_INFINITY;
      cards.forEach((card) => {
        const rect = card.getBoundingClientRect();
        const distance = Math.max(
          0,
          Math.hypot(
            event.clientX - (rect.left + rect.width / 2),
            event.clientY - (rect.top + rect.height / 2),
          ) -
            Math.max(rect.width, rect.height) / 2,
        );
        nearest = Math.min(nearest, distance);
        const intensity = distance <= 150 ? 1 : distance <= 225 ? (225 - distance) / 75 : 0;
        card.style.setProperty("--glow-x", `${((event.clientX - rect.left) / rect.width) * 100}%`);
        card.style.setProperty("--glow-y", `${((event.clientY - rect.top) / rect.height) * 100}%`);
        card.style.setProperty("--glow-intensity", String(intensity));
      });
      gsap.to(spotlight, {
        left: event.clientX,
        top: event.clientY,
        opacity: nearest <= 225 ? Math.max(0, (225 - nearest) / 225) * 0.75 : 0,
        duration: 0.15,
        ease: "power2.out",
      });
    };
    document.addEventListener("mousemove", move);
    return () => {
      document.removeEventListener("mousemove", move);
      spotlight.remove();
    };
  }, [mobile]);

  return (
    <div ref={sectionRef} className={styles.grid}>
      {movies.slice(0, 6).map((movie) => {
        const year = movie.release_date?.slice(0, 4);
        const rating = movie.vote_average ? movie.vote_average.toFixed(1) : null;
        return (
          <Link
            key={movie.tmdb_id}
            href={`/media/${movie.media_type || "movie"}/${movie.tmdb_id}`}
            className={styles.link}
          >
            <ParticleCard disableAnimations={mobile}>
              <Image
                src={movie.poster_path!}
                alt={`${movie.title} poster`}
                fill
                sizes="(max-width: 599px) 90vw, (max-width: 1023px) 45vw, 30vw"
                className={styles.image}
              />
              <div className={styles.scrim} />
              <div className={styles.label}>
                {[year, rating && `★ ${rating}`].filter(Boolean).join(" · ") || "Featured"}
              </div>
              <div className={styles.content}>
                <p className={styles.eyebrow}>Now showing</p>
                <h3 className={styles.title}>{movie.title}</h3>
                {movie.overview && <p className={styles.description}>{movie.overview}</p>}
              </div>
            </ParticleCard>
          </Link>
        );
      })}
    </div>
  );
}
