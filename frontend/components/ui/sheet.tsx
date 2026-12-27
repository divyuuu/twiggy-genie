"use client";

/** A panel that slides up from the bottom, for the cart on a phone. */
import { Dialog } from "@base-ui/react/dialog";
import { XIcon } from "lucide-react";
import { Button } from "@/components/ui/button";

export const Sheet = Dialog.Root;
export const SheetTrigger = Dialog.Trigger;

export function SheetContent({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Dialog.Portal>
      <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/65 transition-opacity duration-200 data-ending-style:opacity-0 data-starting-style:opacity-0" />
      <Dialog.Popup className="fixed inset-x-0 bottom-0 z-40 max-h-[85dvh] overflow-y-auto overscroll-contain rounded-t-3xl border-t bg-popover p-5 pb-[max(1.5rem,env(safe-area-inset-bottom))] transition-transform duration-300 ease-out data-ending-style:translate-y-full data-starting-style:translate-y-full motion-reduce:transition-none">
        <div className="mb-5 flex items-center justify-between">
          <Dialog.Title className="type-wide text-3xl leading-none">{title}</Dialog.Title>
          <Dialog.Close render={<Button variant="ghost" size="icon" aria-label="Close" />}>
            <XIcon aria-hidden />
          </Dialog.Close>
        </div>
        {children}
      </Dialog.Popup>
    </Dialog.Portal>
  );
}
