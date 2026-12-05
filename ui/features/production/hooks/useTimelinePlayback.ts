"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Timeline } from "../models/timeline";

/** Own one video element; changing sources pauses and replaces its only source.
 *
 * Two transport modes share that element. "all" plays the whole movie: the
 * combined file when one exists, otherwise every clip in order, advancing at
 * each boundary. "clip" plays a single chunk and stops at its end.
 */
export function useTimelinePlayback(manifest: Timeline) {
  const video = useRef<HTMLVideoElement>(null);
  const combined = manifest.movie_url;
  const total = Number(manifest.duration_text);
  const [mode, setMode] = useState<"all" | "clip">(combined ? "all" : "clip");
  const [index, setIndex] = useState(0);
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [buffering, setBuffering] = useState(false);
  const [error, setError] = useState(false);
  const usesMovie = mode === "all" && Boolean(combined);
  const chunk = manifest.chunks[index];
  const url = usesMovie ? combined! : chunk.url;
  const duration = usesMovie ? total : Number(chunk.duration_text);
  const wanted = useRef<{ url: string; play: boolean; time: number }>({ url, play: false, time: 0 });

  const loadSource = useCallback((source: string, play: boolean, time = 0) => {
    const element = video.current; if (!element) return;
    element.pause(); wanted.current = { url: source, play, time };
    setError(false); setBuffering(true); setPosition(time);
    element.src = source; element.load();
  }, []);

  // A ref callback runs again whenever its identity changes, so this one depends
  // on nothing: a saved script or an applied edit replaces the manifest object,
  // and a re-attach would otherwise reload the element back to the first clip.
  const attachVideo = useCallback((element: HTMLVideoElement | null) => {
    video.current = element;
    if (!element) return;
    // Only an element with no source of its own needs the current one.
    if (!element.getAttribute("src")) { element.src = wanted.current.url; element.load(); }
    return () => { element.pause(); element.removeAttribute("src"); element.load(); video.current = null; };
  }, []);

  // A regenerated clip publishes new media at a new URL and its predecessor is
  // deleted, so the element follows the manifest instead of holding a source
  // that no longer exists.
  useEffect(() => {
    if (video.current && wanted.current.url !== url) loadSource(url, playing, 0);
  }, [url, playing, loadSource]);

  const selectChunk = (next: number) => {
    if (next < 0 || next >= manifest.chunks.length) return;
    setMode("clip"); setIndex(next); loadSource(manifest.chunks[next].url, true);
  };

  const playAll = () => {
    setMode("all");
    if (combined) { loadSource(combined, true); return; }
    setIndex(0); loadSource(manifest.chunks[0].url, true);
  };

  const toggle = () => {
    const element = video.current; if (!element) return;
    if (element.paused) void element.play().catch(() => setBuffering(false)); else element.pause();
  };

  /** Seek on the transport's own scale: whole-movie seconds, or clip seconds. */
  const seek = (time: number) => {
    const element = video.current; if (!element) return;
    if (mode === "clip" || usesMovie) {
      element.currentTime = Math.max(0, Math.min(time, duration));
      setPosition(element.currentTime);
      return;
    }
    const wall = Math.max(0, Math.min(time, total));
    const target = Math.max(0, manifest.chunks.findLastIndex(item => wall >= Number(item.start_text)));
    const offset = wall - Number(manifest.chunks[target].start_text);
    if (target === index) { element.currentTime = offset; setPosition(offset); return; }
    setIndex(target); loadSource(manifest.chunks[target].url, !element.paused, offset);
  };

  /** Move the playhead on the sequence's own scale, entering whole-movie mode.
   *
   * The ruler spans the finished movie, so dragging it must cross clip
   * boundaries even when a single clip was selected.
   */
  const scrub = (wall: number) => {
    const element = video.current;
    const time = Math.max(0, Math.min(wall, total));
    setMode("all");
    if (combined) {
      if (element?.getAttribute("src") === combined) { element.currentTime = time; setPosition(time); }
      else loadSource(combined, false, time);
      return;
    }
    const target = Math.max(0, manifest.chunks.findLastIndex(item => time >= Number(item.start_text)));
    const offset = time - Number(manifest.chunks[target].start_text);
    if (target === index && element?.getAttribute("src") === manifest.chunks[target].url) {
      element.currentTime = offset; setPosition(offset); return;
    }
    setIndex(target); loadSource(manifest.chunks[target].url, Boolean(element && !element.paused), offset);
  };

  const current = () => {
    const element = video.current;
    return element?.getAttribute("src") === wanted.current.url &&
      (!element.currentSrc || element.currentSrc === new URL(wanted.current.url, document.baseURI).href);
  };

  /** Continue into the next clip only while playing the whole movie as clips. */
  const advance = () => {
    const next = index + 1;
    if (mode !== "all" || combined || next >= manifest.chunks.length) return false;
    setIndex(next); loadSource(manifest.chunks[next].url, true);
    return true;
  };

  const events = {
    onLoadedMetadata: () => { if (!current()) return; const element = video.current!; element.currentTime = wanted.current.time; if (wanted.current.play) void element.play().catch(() => setBuffering(false)); },
    onTimeUpdate: () => { if (current()) setPosition(video.current!.currentTime); },
    onWaiting: () => { if (current()) setBuffering(true); },
    onCanPlay: () => { if (current()) setBuffering(false); },
    onPlaying: () => { if (current()) { setBuffering(false); setPlaying(true); } },
    onPlay: () => { if (current()) setPlaying(true); },
    onPause: () => { if (current()) setPlaying(false); },
    onEnded: () => { if (current() && !advance()) { video.current!.pause(); setBuffering(false); setPlaying(false); } },
    onError: () => { if (current()) { setError(true); setBuffering(false); } },
  };

  const globalPosition = usesMovie ? position : Number(chunk.start_text) + position;
  const active = mode === "clip" || !usesMovie ? index
    : Math.max(0, manifest.chunks.findLastIndex(item => globalPosition >= Number(item.start_text)));
  return {
    attachVideo, mode, selection: mode === "clip" ? index : null, active, position, globalPosition,
    duration, total, buffering, error, playing, events, selectChunk, playAll, toggle, seek, scrub,
    retry: () => loadSource(url, false, position),
  };
}
