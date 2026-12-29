import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Alumnx Agent",
  description: "Ask about Alumnx programs and find matching jobs.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
