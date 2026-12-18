import { useState } from "react";
import { Globe2 } from "lucide-react";
import { Link } from "react-router-dom";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { getToken } from "@/lib/auth";
import { fetchMyRecords } from "@/lib/api";
import type { SiteChoice } from "@/lib/search";

type Site = { id: string; url: string };
type Props = { value: SiteChoice[]; change: (next: SiteChoice[]) => void; disabled: boolean };

export function RequesterSites({ value, change, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const [sites, setSites] = useState<Site[]>([]);
  const [status, setStatus] = useState("");
  const [draft, setDraft] = useState<SiteChoice[]>([]);

  async function choose() {
    setOpen(true);
    setSites([]);
    setDraft([]);
    if (!getToken()) {
      setStatus("登录后可选择自己的认证网站，也可以直接粘贴一个公开网址。");
      return;
    }
    setStatus("正在获取认证列表…");
    try {
      const rows = await fetchMyRecords();
      const verified = rows.filter(r => r.record.verified).map(({record: {id, url}}) => ({id, url}));
      setSites(verified);
      setDraft(value.filter(choice => verified.some(s => s.id === choice.record_id)));
      setStatus(verified.length ? "" : "还没有已认证的网站。");
    } catch {
      setStatus("暂时无法获取网站，请检查登录状态后重试。");
    }
  }

  return <>
    <button type="button" className="hub-mcp hub-requester" onClick={choose} disabled={disabled}
      aria-haspopup="dialog" aria-label="结合我的网站理解本次需求" title="结合我的网站理解本次需求">
      <Globe2 size={17} aria-hidden />我的网站{value.length > 0 && <b>{value.length}</b>}
    </button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="w-[min(92vw,480px)] max-h-[85svh] overflow-y-auto rounded-2xl">
        <DialogTitle>结合我的网站理解需求</DialogTitle>
        <DialogDescription>仅本次使用，最多选 3 个。选中后，输入框里的其他网址不会另行读取。发送后会把所选网站的公开正文交给 AI 提炼背景。你可以先修改需求卡，再确认搜索。</DialogDescription>
        {status && <p className="text-sm" role="status">{status}</p>}
        {sites.map(({id,url}) => {
          const selected = draft.find(s => s.record_id === id);
          return <div key={id} className="flex gap-3 items-center p-3 rounded-xl border border-border">
            <label className="flex items-center gap-3 flex-1 min-w-0 text-sm cursor-pointer">
              <input type="checkbox" checked={!!selected} disabled={!selected && draft.length >= 3}
                onChange={() => setDraft(selected ? draft.filter(s => s.record_id !== id) :
                  [...draft, {record_id:id, role:"其他"}])} />
              <span className="truncate" title={url}>{url.replace(/^https?:\/\//,"")}</span>
            </label>
            {selected && <select aria-label={url+" 的网站类型"} value={selected.role} className="rounded-lg bg-secondary text-sm p-1"
              onChange={e => setDraft(draft.map(s => s.record_id === id ? {...s, role:e.target.value} : s))}>
              {["其他","个人","公司","产品"].map(role => <option key={role}>{role}</option>)}
            </select>}
          </div>;
        })}
        <div className="flex items-center justify-between gap-2 text-sm">
          <Link className="text-primary" to={getToken()?"/record":"/login"}>{getToken()?"认证新网站":"去登录"}</Link>
          <button type="button" className="hub-cta" onClick={()=>{change(draft);setOpen(false)}}>
            {draft.length ? "使用所选网站" : "仅用输入内容"}
          </button>
        </div>
      </DialogContent>
    </Dialog>
  </>;
}
