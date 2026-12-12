import { useCallback, useRef, useState } from "react";

/**
 * 실행 취소 기록. commit = 바로 한 단계, live = 끄는 동안(기록 없이 화면만), settle = 끈 것을 한 단계로.
 * 슬라이더 · 끌기는 live 를 여러 번 부르고 손을 뗄 때 settle 한 번.
 */
export function useHistory<T>(initial: T, limit = 100) {
  const [value, setValue] = useState(initial);
  const past = useRef<T[]>([]);
  const future = useRef<T[]>([]);
  const liveBase = useRef<T | null>(null);
  const current = useRef(initial);
  const [, bump] = useState(0);

  const set = (next: T) => {
    current.current = next;
    setValue(next);
  };
  const push = (snapshot: T) => {
    past.current = [...past.current.slice(-(limit - 1)), snapshot];
    future.current = [];
  };

  const settle = useCallback(() => {
    if (liveBase.current === null) return;
    push(liveBase.current);
    liveBase.current = null;
    bump((n) => n + 1);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const commit = useCallback((next: T) => {
    if (liveBase.current !== null) {
      push(liveBase.current);
      liveBase.current = null;
    } else push(current.current);
    set(next);
    bump((n) => n + 1);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const live = useCallback((next: T) => {
    if (liveBase.current === null) liveBase.current = current.current;
    set(next);
  }, []);

  /** 기록 없이 값만 고치기(안내를 닫음처럼 되돌릴 것이 아닌 것). */
  const amend = useCallback((next: T) => set(next), []); // eslint-disable-line react-hooks/exhaustive-deps

  const undo = useCallback(() => {
    settle();
    const prev = past.current.at(-1);
    if (prev === undefined) return;
    past.current = past.current.slice(0, -1);
    future.current = [current.current, ...future.current];
    set(prev);
    bump((n) => n + 1);
  }, [settle]);

  const redo = useCallback(() => {
    const next = future.current[0];
    if (next === undefined) return;
    future.current = future.current.slice(1);
    past.current = [...past.current, current.current];
    set(next);
    bump((n) => n + 1);
  }, []);

  /** 처음 불러온 값(기록 없이). */
  const reset = useCallback((next: T) => {
    past.current = [];
    future.current = [];
    liveBase.current = null;
    set(next);
  }, []);

  return { value, commit, live, settle, amend, undo, redo, reset, canUndo: past.current.length > 0, canRedo: future.current.length > 0, get: () => current.current };
}
