"use client";

import { useMemo, useState } from "react";

import { movieTypes } from "@/lib/movie-types";

import { OptionWheel } from "./option-wheel";

export function MovieTypeWheel() {
  const [selectedIndex, setSelectedIndex] = useState(2);
  const labels = useMemo(() => movieTypes.map((type) => type.name), []);
  const selectedType = movieTypes[selectedIndex];

  return (
    <aside className="pointer-events-auto absolute top-[18%] bottom-[14%] left-0 z-10 hidden w-[24rem] pl-6 md:block lg:w-[29rem] lg:pl-10">
      <div className="mb-6 max-w-[18rem] border-l border-[#45f0d0]/50 pl-4">
        <p className="text-xs font-semibold tracking-[0.28em] text-[#45f0d0] uppercase">
          Explore types
        </p>
        <h2 className="mt-3 text-2xl font-black tracking-tight text-white">
          {selectedType.name} movies
        </h2>
        <p className="mt-3 text-sm leading-6 text-slate-300">{selectedType.description}</p>
      </div>
      <OptionWheel
        items={labels}
        defaultSelected={selectedIndex}
        onChange={(index) => setSelectedIndex(index)}
        fontSize={2.45}
        spacing={1.18}
        tilt={5.5}
        curve={1.1}
        blur={1.2}
        fade={0.23}
        minOpacity={0.16}
        activeColor="#45f0d0"
        textColor="#94a3b8"
        inset={4}
        loop
      />
    </aside>
  );
}
