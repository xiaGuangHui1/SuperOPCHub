/**
 * 收录说明 —— 告诉站主：我们是什么、收录什么、不收录什么、怎么拒绝、免责。
 *
 * 这是「找人搜索引擎」定位下必须有的公开说明页（配套 /optout 下架入口）。
 */

import { Link, useNavigate } from "react-router-dom";
import { FaArrowLeft } from "react-icons/fa";
import { PageMeta } from "@/components/common/PageMeta";
import { Header } from "@/components/generated/Header";
import { Button } from "@/components/ui/button";

const UA = "SuperOPCHubBot/0.1 (+https://github.com/xiaGuangHui1/SuperOPCHub; polite crawler)";

export default function IndexInfo() {
  const navigate = useNavigate();
  const goBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate("/");
  };
  return (
    <>
      <PageMeta
        title="收录说明 - Super OPC Hub"
        description="Super OPC Hub 收录哪些网站、如何拒绝收录，以及信息来源与免责声明。"
      />
      <div className="hub-page pb-24">
        <Header />
        <main className="pt-20 px-4 sm:px-6">
          <div className="max-w-2xl mx-auto space-y-6 text-sm text-secondary-foreground leading-relaxed">
            <div className="-mt-4 -mb-2 -ml-2">
              <Button
                variant="ghost"
                onClick={goBack}
                className="gap-2 text-secondary-foreground hover:bg-secondary hover:text-foreground"
              >
                <FaArrowLeft className="w-3.5 h-3.5" />
                返回
              </Button>
            </div>
            <div>
              <h1 className="text-2xl font-bold text-foreground mb-2">收录说明</h1>
              <p>
                Super OPC Hub 是一个「找人的搜索引擎」：输入你要做的事，
                帮你找到公开在网上、能做成这件事的个人网站。结果展示的是
                网站标题、摘要和原链接，点进去就是他的站。
              </p>
            </div>

            <section className="bg-card border border-border rounded-xl p-5 space-y-2">
              <h2 className="text-base font-semibold text-foreground">我们会收录什么</h2>
              <ul className="list-disc pl-5 space-y-1">
                <li>公开可访问的个人网站、作品集、接单页、技术博客</li>
                <li>站上公开写的「关于我」「服务内容」「作品/案例」等自我介绍页面</li>
                <li>公开的 GitHub 主页等第三方公开信息（作为佐证）</li>
              </ul>
            </section>

            <section className="bg-card border border-border rounded-xl p-5 space-y-2">
              <h2 className="text-base font-semibold text-foreground">我们不收录什么</h2>
              <ul className="list-disc pl-5 space-y-1">
                <li>需要登录、付费或私密才能看到的内容</li>
                <li>robots.txt 明确禁止抓取的页面</li>
                <li>身份证号、金融账户、行踪、健康等敏感个人信息</li>
                <li>未成年人信息</li>
                <li>已经在「不收录名单」里的网站</li>
              </ul>
            </section>

            <section className="bg-card border border-border rounded-xl p-5 space-y-2">
              <h2 className="text-base font-semibold text-foreground">我们的爬虫</h2>
              <p>
                抓取请求会带上这个 User-Agent：<code className="text-xs bg-secondary px-1 py-0.5 rounded break-all">{UA}</code>
              </p>
              <ul className="list-disc pl-5 space-y-1">
                <li>遵守目标网站的 robots.txt</li>
                <li>只读公开页面，按域名限速，单个站最多读首页和「关于/联系」等少数页面</li>
                <li>不绕过验证码、登录或其他访问限制</li>
              </ul>
            </section>

            <section className="bg-card border border-border rounded-xl p-5 space-y-2">
              <h2 className="text-base font-semibold text-foreground">如何拒绝收录</h2>
              <ul className="list-disc pl-5 space-y-1">
                <li>
                  在自己的网站 robots.txt 里禁止我们的爬虫，或在页面加上
                  <code className="text-xs bg-secondary px-1 py-0.5 rounded mx-1">&lt;meta name="robots" content="noindex"&gt;</code>
                </li>
                <li>
                  或者直接填
                  <Link to="/optout" className="text-primary hover:underline mx-1">
                    下架申请
                  </Link>
                  ：没收录的直接拉黑；已收录的核实后删除档案、正文和索引，并记入不收录名单
                </li>
              </ul>
            </section>

            <section className="bg-card border border-border rounded-xl p-5 space-y-2">
              <h2 className="text-base font-semibold text-foreground">信息来源与免责声明</h2>
              <ul className="list-disc pl-5 space-y-1">
                <li>搜索结果来自公开网页，我们只做摘要整理并标注来源链接</li>
                <li>平台不保证信息的准确性和时效性，请以原网站为准</li>
                <li>平台仅提供信息索引，不参与双方沟通与交易，相关事宜由双方自行负责</li>
              </ul>
            </section>

            <div className="text-center">
              <Link to="/optout" className="text-primary hover:underline">
                不想被收录？点这里 →
              </Link>
            </div>
          </div>
        </main>
      </div>
    </>
  );
}
