"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { StoryboardPage } from "@/features/storyboard/StoryboardPage";

/** ?project= 가 바뀌면 화면을 새로 연다(다른 프로젝트로 넘어와도 새로 고침이 필요 없게). */
function Keyed() {
  const project = useSearchParams().get("project") ?? "";
  return <StoryboardPage key={project} />;
}

export default function Page() {
  return (
    <Suspense fallback={null}>
      <Keyed />
    </Suspense>
  );
}
