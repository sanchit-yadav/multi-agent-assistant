import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { fetchMeta } from "@/lib/meta";

const plusJakarta = localFont({
  src: "./fonts/plus-jakarta-sans-latin-wght-normal.woff2",
  weight: "200 800",
  variable: "--font-plus-jakarta",
  display: "swap",
});

const jetbrainsMono = localFont({
  src: "./fonts/jetbrains-mono-latin-wght-normal.woff2",
  weight: "100 800",
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export async function generateMetadata(): Promise<Metadata> {
  const { meta } = await fetchMeta();
  if (!meta) {
    return {
      title: "Service Connecting...",
      description: "Loading workspace metadata from backend /meta endpoint.",
    };
  }
  return {
    title: `${meta.app_name} — ${meta.app_tagline}`,
    description: meta.app_description,
  };
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${plusJakarta.variable} ${jetbrainsMono.variable}`}>
      <body className="font-sans antialiased bg-[#070a12] text-slate-100 selection:bg-cyan-400/25 selection:text-cyan-100">
        {children}
      </body>
    </html>
  );
}
