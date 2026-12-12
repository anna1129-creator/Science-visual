"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { isWay, LAST_WAY, wayHref } from "@/features/shell/nav";

/** [영상] 칸: 마지막에 쓰던 방법(처음이면 논문으로 만들기) 화면으로. */
export default function Page() {
  const router = useRouter();
  useEffect(() => {
    let last: string | null = null;
    try {
      last = window.localStorage.getItem(LAST_WAY);
    } catch {
      last = null;
    }
    router.replace(wayHref(isWay(last) ? last : "paper"));
  }, [router]);
  return null;
}
