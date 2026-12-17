import { Headset } from "lucide-react";
import { Dialog, DialogTrigger, DialogContent, DialogTitle, DialogDescription } from "./ui/dialog";

export function ContactFab() {
  return (
    <Dialog>
      <DialogTrigger className="hub-support">
        <Headset size={16} aria-hidden />联系客服
      </DialogTrigger>
      <DialogContent className="w-[min(90vw,330px)] rounded-2xl text-center">
        <DialogTitle>联系客服</DialogTitle>
        <DialogDescription>用微信扫码，备注你遇到的问题。</DialogDescription>
        <img src="/wechat-qr.png" alt="客服微信二维码" className="max-h-[54svh] mx-auto rounded-xl object-contain" />
      </DialogContent>
    </Dialog>
  );
}
