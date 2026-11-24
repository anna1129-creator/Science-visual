"use client";

import { useParams } from "next/navigation";
import { FigureEditor } from "@/features/figure/FigureEditor";

export default function Page() {
  const params = useParams<{ id: string }>();
  return <FigureEditor figureId={Number(params.id)} />;
}
