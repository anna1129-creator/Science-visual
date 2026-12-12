"use client";

import { useParams } from "next/navigation";
import { ImageEditor } from "@/features/imageedit/ImageEditor";

export default function Page() {
  const params = useParams<{ id: string }>();
  return <ImageEditor key={params.id} docId={Number(params.id)} />;
}
