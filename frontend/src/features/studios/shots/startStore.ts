import { create } from "zustand";

/** 시작 방법에서 '사진으로 시작'을 고르면 도형 칸의 사진 칸을 펼쳐 둔다(저장하지 않음). */
export const useStart = create<{ photoOpen: boolean; setPhotoOpen: (open: boolean) => void }>((set) => ({
  photoOpen: false,
  setPhotoOpen: (photoOpen) => set({ photoOpen }),
}));
