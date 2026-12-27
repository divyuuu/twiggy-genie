import type { Metadata, Viewport } from "next";
import { Anek_Latin } from "next/font/google";
import { connection } from "next/server";
import { MotionProvider } from "@/components/motion-provider";
import { WakingBanner } from "@/components/waking-banner";
import "./globals.css";

// Downloaded when the app is built and served by us, so no visitor contacts Google.
const anek = Anek_Latin({ subsets: ["latin"], axes: ["wdth"], variable: "--font-anek" });

export const metadata: Metadata = {
  title: { default: "Twiggy Genie", template: "%s · Twiggy Genie" },
  description:
    "Tell Genie what you want to eat. It keeps to your diet, allergies and budget, and orders only after your yes.",
};

export const viewport: Viewport = {
  themeColor: "#110d0a",
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Every page needs a fresh nonce for its scripts (see proxy.ts), so none is built in advance.
  await connection();
  return (
    <html lang="en" className={`${anek.variable} dark antialiased`}>
      <body>
        <MotionProvider>
          <WakingBanner />
          {children}
        </MotionProvider>
      </body>
    </html>
  );
}
