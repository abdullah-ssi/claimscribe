import type { Metadata } from "next";
import { DemoApp } from "@/components/demo/DemoApp";
import { PRODUCT_NAME } from "@/lib/brand";

export const metadata: Metadata = { title: `Live demo - ${PRODUCT_NAME}` };

export default function DemoPage() {
  return <DemoApp />;
}
