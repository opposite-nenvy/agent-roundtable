/* Native frontend for the local Agent room. */

const state = {
  cli: {}, models: {}, quotas: {}, codexEfforts: [], access: {},
  sessions: [], session: null, currentSessionId: null, runState: {},
  eventSeq: 0, loading: null, streams: new Map(), drafts: new Map(), replyTo: "",
  attachments: [], uploading: false, ctxAgentId: "", ctxSessionId: "", editingAgentId: "",
  renamingSessionId: "", roundsValue: 1,
  plan: null, planSig: "", planTimer: null, planRequest: null, submitting: false,
  liveTimer: null, streamDurTimer: null, pendingPaint: new Set(), paintFrame: 0,
};

const $ = (id) => document.getElementById(id);
const compactView = matchMedia("(max-width: 1200px)");
const AGENT_COLORS = {
  codex: "#1F6E52",
  antigravity: "#2457A6",
  codebuddy: "#B35C1E",
  summarizer: "#424245",
};
const LEGACY_TAILWIND_COLORS = {
  "#059669": "#1F6E52",
  "#4f46e5": "#2457A6",
  "#d97706": "#B35C1E",
  "#7c3aed": "#424245",
};
const agentColor = (id, color) => {
  const c = String(color || "").trim();
  if (/^#[0-9a-f]{6}$/i.test(c)) {
    return LEGACY_TAILWIND_COLORS[c.toLowerCase()] || c;
  }
  return AGENT_COLORS[id] || "#424245";
};
const ICON_DOC = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 2.5h5.2L12.5 5.8V13.5h-8.5v-11z" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"/><path d="M9 2.5V6h3.5" stroke="currentColor" stroke-width="1.35" stroke-linejoin="round"/></svg>';
const ICON_CLOSE_SM = '<svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4.5 4.5l7 7M11.5 4.5l-7 7" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>';
const ICON_PIN_SM = '<svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M5.5 2.75h5l-.6 3.7 1.85 1.8v1.25H4.25V8.25L6.1 6.45l-.6-3.7zM8 9.5v4" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const ICON_CHEVRON = '<svg class="compare-chevron" width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M6 3.75L10.25 8 6 12.25" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const STARTER_LAST_KEY = "agent-group-chat:last-starters";
const STARTER_IDEAS = [
  {
    tag: "旅行攻略",
    text: "4 天短途游去川西还是云南？对比路线、预算与避坑",
    prompt: "准备趁假期安排 4 天短途旅行，在川西和云南之间纠结，主要想风景好、节奏别太赶。请对比两个地方的行程安排、预算区间和最容易踩的坑。",
  },
  {
    tag: "消费选购",
    text: "预算 5000 元买轻薄本，日常办公加轻度剪辑怎么选？",
    prompt: "预算 5000 元左右想买一台轻薄笔记本，主要用来日常办公、多开网页和偶尔轻度视频剪辑。请给出选购优先级、关键配置底线和最容易踩的坑。",
  },
  {
    tag: "作息健康",
    text: "久坐加班且睡眠浅，如何设计一套能坚持的晚间恢复方案？",
    prompt: "平时经常久坐加班、晚上入睡慢且睡眠浅，试过很多完美计划都坚持不下来。请给出一套门槛低、普通人工作日真的能坚持的晚间作息与轻运动方案。",
  },
  {
    tag: "换机决策",
    text: "手机用了三年开始卡顿，换电池再战两年还是直接换新？",
    prompt: "现在的主力手机已经用了三年，续航明显下降且偶尔发烫卡顿。请从使用体验、总持有成本、二手残值和安全更新几个角度，帮我评估换官方电池还是直接换新机更划算。",
  },
  {
    tag: "租房避坑",
    text: "换租看房最容易忽略哪些隐形坑？整理一份现场核对清单",
    prompt: "最近准备换租一套一居室，之前吃过隔音差和退租扣押金的亏。请整理一份看房现场 10 分钟就能逐项检查的避坑清单，以及签合同前必须谈清楚的条款。",
  },
  {
    tag: "个人理财",
    text: "手里有一笔闲钱不想承受高波动，如何做稳健的分层配置？",
    prompt: "手头攒了一笔未来 1 到 3 年可能用得上的闲钱，希望跑赢活期但不想承受股市式的大幅回撤。请给出不同流动性与风险层级的稳健配置思路，并指出常见误区。",
  },
  {
    tag: "饮食减脂",
    text: "外卖党想控糖减脂又没时间做饭，工作日三餐怎么搭不挨饿？",
    prompt: "工作日全靠点外卖和便利店解决三餐，想在不挨饿、不吃水煮菜的前提下稳步减脂。请给出一套可直接照点的高蛋白低 GI 搭配原则、避雷菜品和加餐方案。",
  },
  {
    tag: "职场沟通",
    text: "需求临时加塞且工期不给延，怎么向上级沟通争取资源？",
    prompt: "手头项目排期已经很满，上级又临时塞进一个紧急需求且希望原定交付不延期。请提供几种不伤和气、能把取舍和风险讲清楚的沟通话术与谈判策略。",
  },
  {
    tag: "学习规划",
    text: "下班每天只有 1 小时，如何系统学一门新技能不半途而废？",
    prompt: "工作日下班后只有 1 小时左右精力，想系统掌握一门能提升竞争力的新技能，但以前经常学两周就中断。请设计一套低启动门槛、有正向反馈的 30 天学习闭环。",
  },
  {
    tag: "家用电器",
    text: "洗烘一体机和独立热泵烘干机差价不小，小户型值不值得上？",
    prompt: "家里阳台空间有限且南方梅雨季衣服难干，正在纠结洗烘一体机还是洗烘套装（独立热泵烘干机）。请从烘干效果、绒毛清理、噪音寿命和空间布局做客观对比。",
  },
  {
    tag: "买车纠结",
    text: "预算 15 万家用代步，纯电、插混还是燃油车更省心省钱？",
    prompt: "预算 15 万左右买家庭第一辆车，平时工作日通勤 30 公里、节假日偶尔跑 500 公里高速，家里暂未装私人充电桩。请算清 5 年综合成本并对比纯电、插混和油车。",
  },
  {
    tag: "体检调理",
    text: "体检发现轻度脂肪肝和尿酸偏高，饮食和运动该怎么调整？",
    prompt: "最近体检报告提示轻度脂肪肝和尿酸略高，平时应酬不多但爱喝含糖饮料、久坐少动。请给出普通人容易落地的饮食红黑榜、喝水习惯和循序渐进的运动建议。",
  },
  {
    tag: "信息整理",
    text: "资料散落在微信、网盘和笔记里，怎么搭极简个人知识库？",
    prompt: "平时收藏的文章、截图、账单和工作文档散落在微信、手机相册、网盘和几个笔记软件里，要用时总找不到。请设计一套维护成本极低、不折腾工具的归档与检索方案。",
  },
  {
    tag: "副业评估",
    text: "想利用周末探索副业，如何筛选靠谱方向并避开割韭菜坑？",
    prompt: "想在不影响主业的前提下利用周末尝试副业增收，但网上教程真假难辨。请给出评估副业可行性的核心维度、低成本试错步骤，以及最常见的割韭菜套路。",
  },
  {
    tag: "居家改造",
    text: "租来的小卧室花 1000 元内提升幸福感，优先改哪些地方？",
    prompt: "目前住在一间 12 平米的出租屋卧室，不想大动干戈也不想退租带不走，预算控制在 1000 元以内。请按投入产出比排序，推荐最能立竿见影提升居住舒适度的改造项。",
  },
  {
    tag: "送礼灵感",
    text: "给长辈或伴侣挑实用又不敷衍的礼物，不同预算怎么选不踩雷？",
    prompt: "每逢节日或生日挑礼物都很头疼，既怕买到闲置落灰的摆设，又怕太普通显得敷衍。请按 300 元、800 元、2000 元三档，给出兼顾实用与仪式感的选礼思路。",
  },
  {
    tag: "面试准备",
    text: "跳槽面试总卡在项目深挖和谈薪环节，怎么准备高分回答？",
    prompt: "近期准备跳槽，简历过筛率还可以，但一到二面深挖项目难点或终面谈期望薪资就容易被动。请拆解面试官背后的考察意图，给出结构化复盘模板与谈薪策略。",
  },
  {
    tag: "英语提升",
    text: "哑巴英语想练到能日常交流和开会，哪套训练路径见效最快？",
    prompt: "阅读英文文档基本没问题，但一到开口表达或听懂母语者正常语速就卡壳。请制定一套每天 30 分钟、不背死单词书、重点突破听说流畅度的 8 周实战计划。",
  },
  {
    tag: "厨房新手",
    text: "想告别高油外卖，有哪些 20 分钟内搞定的快手家常菜组合？",
    prompt: "厨艺偏新手、下班到家很累，想自己做饭但怕备菜和洗碗太折腾。请推荐一套周末半小时预处理 + 工作日 20 分钟出锅的一周快手菜谱和必备调味清单。",
  },
  {
    tag: "数码桌搭",
    text: "每天盯屏幕 10 小时肩颈酸痛，显示器和工学椅怎么配最值？",
    prompt: "每天面对电脑超过 10 小时，最近肩颈僵硬、眼睛干涩。如果总预算 3500 元升级桌面办公环境，显示器、支架、键盘灯光和人体工学椅应该怎么分配预算最合理？",
  },
  {
    tag: "保险配置",
    text: "成年人配基础保障，百万医疗、重疾和意外险怎么买不花冤枉钱？",
    prompt: "30 岁左右普通上班族想给自己和家人补齐基础商业保险，不想被推销捆绑返还型产品。请讲清百万医疗、重疾、定期寿险和意外险的配置顺序、保额参考与健康告知要点。",
  },
  {
    tag: "养宠准备",
    text: "独居上班族想养猫，从预算、精力到新手避坑要提前考虑什么？",
    prompt: "一个人租房住、早九晚七上班，很想养一只猫陪伴，但担心一时冲动照顾不好。请客观分析每月真实开销、出差应急方案、封窗驱虫等硬性准备与劝退点。",
  },
  {
    tag: "精简打包",
    text: "去多雨温差大的城市玩一周，怎么用 20 寸登机箱精简打包？",
    prompt: "计划去一个早晚温差 15 度且可能随时下雨的城市旅行 7 天，不想托运行李只想带一只 20 寸登机箱。请给出一份极简分层穿搭公式、必备小物和最容易白带的鸡肋物品。",
  },
  {
    tag: "社交破冰",
    text: "换了新城市或新团队朋友很少，成年人怎么自然拓展高质量社交？",
    prompt: "换到新城市工作一段时间，除了同事几乎没有线下社交，又不太适应硬聊的相亲或饭局。请给出一套自然、低压力、能慢慢沉淀出同频朋友的破冰路径。",
  },
  {
    tag: "戒掉拖延",
    text: "总忍不住刷短视频熬到深夜，有哪些不靠意志力的戒断办法？",
    prompt: "明明知道明天要早起，晚上躺在床上还是会无意识刷短视频到凌晨一两点，靠立 flag 根本管不住。请从环境阻断、手机设置和替代习惯角度给出真正管用的实操办法。",
  },
  {
    tag: "精力管理",
    text: "每天喝咖啡提神但下午心慌犯困，怎么调整饮食作息稳住精力？",
    prompt: "工作日离不开咖啡，但喝多了下午反而心悸焦躁、傍晚断崖式犯困。请从咖啡因摄入时间窗口、午餐碳水比例、午休时长和茶饮替代方面，给出全天平稳精力的调整方案。",
  },
  {
    tag: "装修避坑",
    text: "第一次做二手房局改，水电、定制柜和报价单里哪些地方最易增项？",
    prompt: "准备对一套老二手房做厨卫翻新和全屋刷漆，预算紧张最怕施工中途不断加钱。请盘点装修报价单里最常见的漏项拆项套路、验收关键节点和合同约定技巧。",
  },
  {
    tag: "情绪复原",
    text: "工作压力大容易内耗失眠，有哪些 10 分钟就能见效的减压法？",
    prompt: "最近事情扎堆，下班后脑子依然停不下来反复反刍未完成的事，情绪紧绷。请给出一套不需要大块时间、下班或睡前 10 分钟就能把思绪收拢并放松下来的实操方法。",
  },
  {
    tag: "合同核对",
    text: "签劳动合同或合作协议时，哪些条款必须逐字核对以免日后吃亏？",
    prompt: "不管是入职签劳动合同还是接外包项目签服务协议，条款又长又晦涩容易直接签字。请列出普通人最容易踩坑的 8 类核心条款，以及发现不对劲时的修改沟通建议。",
  },
  {
    tag: "季度复盘",
    text: "趁周末做一次不流于形式的个人季度复盘，怎么拆解才能落地？",
    prompt: "每次写月度或季度总结都变成流水账，写完下个季度还是老样子。请设计一套 40 分钟能完成的极简个人复盘框架，帮助识别真正该停掉的事和下季度最关键的 3 个动作。",
  },
];

function renderStarterChips() {
  const host = $("starterChips");
  if (!host) return;
  let lastIndices = [];
  try {
    const raw = JSON.parse(localStorage.getItem(STARTER_LAST_KEY) || "[]");
    if (Array.isArray(raw)) lastIndices = raw;
  } catch { /* ignore storage errors */ }

  const lastSet = new Set(lastIndices);
  let pool = STARTER_IDEAS.map((_, idx) => idx).filter((idx) => !lastSet.has(idx));
  if (pool.length < 3) pool = STARTER_IDEAS.map((_, idx) => idx);
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  const picked = pool.slice(0, 3);
  try {
    localStorage.setItem(STARTER_LAST_KEY, JSON.stringify(picked));
  } catch { /* ignore storage errors */ }

  host.innerHTML = picked.map((idx) => {
    const item = STARTER_IDEAS[idx];
    return `
      <button type="button" class="starter-chip" data-prompt="${escapeHtml(item.prompt)}">
        <span class="starter-tag">${escapeHtml(item.tag)}</span>
        <span class="starter-text">${escapeHtml(item.text)}</span>
      </button>
    `;
  }).join("");
}
const post = (action, body = {}, sid = state.currentSessionId) =>
  api(`/api/sessions/${sid}/${action}`, { method: "POST", body: JSON.stringify(body) });
const handle = (action) => async (...args) => {
  try { await action(...args); } catch (err) { showToast(err.message); }
};

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 2800);
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderMarkdown(md) {
  if (!md) return "";
  const codeBlocks = [];
  let text = String(md).replace(/```([\w-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push(`<pre><code>${escapeHtml(code.replace(/\n$/, ""))}</code></pre>`);
    return `@@CODEBLOCK_${idx}@@`;
  });

  const lines = text.split(/\r?\n/);
  const html = [];
  let inUl = false;
  let inOl = false;

  const closeLists = () => {
    if (inUl) { html.push("</ul>"); inUl = false; }
    if (inOl) { html.push("</ol>"); inOl = false; }
  };

  const inlineFmt = (s) => {
    let out = escapeHtml(s);
    out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return out;
  };

  const tableCells = (line) => line.trim().replace(/^\||(?<!\\)\|$/g, "")
    .split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, "|"));
  const tableRule = (cells) => cells.length && cells.every((cell) => /^:?-{3,}:?$/.test(cell));

  for (let i = 0; i < lines.length; i++) {
    const trimmed = lines[i].trim();
    if (trimmed.includes("|") && lines[i + 1]?.includes("|")) {
      const headings = tableCells(trimmed);
      const rule = tableCells(lines[i + 1]);
      if (headings.length === rule.length && tableRule(rule)) {
        closeLists();
        html.push('<div class="table-scroll"><table><thead><tr>');
        for (const heading of headings) html.push(`<th scope="col">${inlineFmt(heading)}</th>`);
        html.push("</tr></thead><tbody>");
        i += 2;
        while (i < lines.length && lines[i].includes("|")) {
          const cells = tableCells(lines[i++]);
          html.push(`<tr>${headings.map((_, col) => `<td>${inlineFmt(cells[col] || "")}</td>`).join("")}</tr>`);
        }
        html.push("</tbody></table></div>");
        i--;
        continue;
      }
    }
    if (/^@@CODEBLOCK_(\d+)@@$/.test(trimmed)) { closeLists(); html.push(trimmed); continue; }
    if (!trimmed) { closeLists(); continue; }
    if (/^---+$/.test(trimmed)) { closeLists(); html.push("<hr />"); continue; }
    const hMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (hMatch) { closeLists(); html.push(`<h${hMatch[1].length}>${inlineFmt(hMatch[2])}</h${hMatch[1].length}>`); continue; }
    if (trimmed.startsWith("> ")) { closeLists(); html.push(`<blockquote>${inlineFmt(trimmed.slice(2))}</blockquote>`); continue; }
    const ulMatch = trimmed.match(/^[-*•]\s+(.+)$/);
    if (ulMatch) {
      if (inOl) { html.push("</ol>"); inOl = false; }
      if (!inUl) { html.push("<ul>"); inUl = true; }
      html.push(`<li>${inlineFmt(ulMatch[1])}</li>`);
      continue;
    }
    const olMatch = trimmed.match(/^\d+[.)]\s+(.+)$/);
    if (olMatch) {
      if (inUl) { html.push("</ul>"); inUl = false; }
      if (!inOl) { html.push("<ol>"); inOl = true; }
      html.push(`<li>${inlineFmt(olMatch[1])}</li>`);
      continue;
    }
    closeLists();
    html.push(`<p>${inlineFmt(trimmed)}</p>`);
  }
  closeLists();

  let finalHtml = html.join("\n");
  codeBlocks.forEach((block, i) => { finalHtml = finalHtml.replace(`@@CODEBLOCK_${i}@@`, () => block); });
  return finalHtml;
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || data.error || `请求失败 (${res.status})`);
  return data;
}

async function copyText(text, okMsg = "已复制到剪贴板") {
  try {
    await navigator.clipboard.writeText(text);
    showToast(okMsg);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    showToast(okMsg);
  }
}

function buildOptionsHtml(list, selectedId) {
  const cur = selectedId || "";
  const hasCur = list.some((item) => item.id === cur);
  const items = hasCur ? list : [{ id: cur, label: cur || "跟随 CLI 默认" }, ...list];
  return items
    .map((item) => `<option value="${escapeHtml(item.id)}" ${item.id === cur ? "selected" : ""}>${escapeHtml(item.label)}</option>`)
    .join("");
}

function renderSessions() {
  if (state.renamingSessionId && document.querySelector(".session-rename-input")) {
    return;
  }
  const list = $("sessionList");
  list.innerHTML = "";
  for (const s of state.sessions) {
    const el = document.createElement("div");
    el.setAttribute("role", "listitem");
    el.dataset.sessionId = s.id;
    el.className = `session-item${s.id === state.currentSessionId ? " active" : ""}${s.unread ? " unread" : ""}${s.pinned ? " pinned" : ""}`;
    el.innerHTML = `
      <button type="button" class="session-select" title="${escapeHtml(s.title)}（双击可修改名称）">
        ${s.pinned ? `<span class="session-pin-icon" title="已置顶">${ICON_PIN_SM}</span>` : ""}
        <span class="session-item-title">${escapeHtml(s.title)}</span>
        ${s.unread ? '<span class="session-unread-dot" title="未读"></span>' : ""}
        ${s.running ? '<span class="session-dot" title="正在讨论"></span>' : ""}
      </button>
      <button type="button" class="session-del" title="删除群聊" aria-label="删除群聊「${escapeHtml(s.title)}」">${ICON_CLOSE_SM}</button>
    `;
    const selectBtn = el.querySelector(".session-select");
    selectBtn.addEventListener("click", handle(async () => {
      if (s.id === state.currentSessionId) return;
      await loadSession(s.id);
    }));
    selectBtn.addEventListener("dblclick", (e) => {
      e.preventDefault();
      e.stopPropagation();
      startInlineSessionRename(s.id);
    });
    el.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      hideAgentContextMenu();
      hideQuotaPopover();
      showSessionContextMenu(e.clientX, e.clientY, s);
    });
    el.querySelector(".session-del").addEventListener("click", handle(async (e) => {
      e.stopPropagation();
      if (!confirm(`确定删除群聊「${s.title}」吗？`)) return;
      await api(`/api/sessions/${s.id}`, { method: "DELETE" });
      await refreshSessions(true);
    }));
    list.appendChild(el);
  }
}

function quotaTone(pct) {
  if (typeof pct !== "number" || !Number.isFinite(pct)) return "none";
  if (pct > 40) return "high";
  if (pct > 15) return "mid";
  return "low";
}

function buildQuotaSvg(pct, size = 16) {
  const r = 6;
  const c = 2 * Math.PI * r;
  const valid = typeof pct === "number" && Number.isFinite(pct);
  const clamped = valid ? Math.max(0, Math.min(100, pct)) : 0;
  const offset = c * (1 - clamped / 100);
  const tone = quotaTone(valid ? clamped : null);
  return `<svg class="quota-svg" width="${size}" height="${size}" viewBox="0 0 16 16" aria-hidden="true">` +
    `<circle class="quota-track" cx="8" cy="8" r="${r}" />` +
    `<circle class="quota-arc ${tone}" cx="8" cy="8" r="${r}" stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${offset.toFixed(2)}" />` +
    `</svg>`;
}

function showQuotaPopover(anchor, ag, quota) {
  const pop = $("quotaPopover");
  if (!pop) return;
  if (quota?.available) {
    const rows = [];
    if (quota.weekly) {
      const p = quota.weekly.remaining_percent;
      rows.push(
        `<div class="quota-pop-row">` +
          `<div class="quota-pop-left"><span class="quota-pop-name">周限额</span>` +
          `<span class="quota-pop-reset">${escapeHtml(quota.weekly.reset_label || "")}</span></div>` +
          `<div class="quota-pop-right"><span>${p}% left</span>${buildQuotaSvg(p, 16)}</div>` +
        `</div>`
      );
    }
    if (quota.five_hour) {
      const p = quota.five_hour.remaining_percent;
      rows.push(
        `<div class="quota-pop-row">` +
          `<div class="quota-pop-left"><span class="quota-pop-name">5 小时限额</span>` +
          `<span class="quota-pop-reset">${escapeHtml(quota.five_hour.reset_label || "")}</span></div>` +
          `<div class="quota-pop-right"><span>${p}% left</span>${buildQuotaSvg(p, 16)}</div>` +
        `</div>`
      );
    }
    pop.innerHTML =
      `<div class="quota-pop-label">用量（点击刷新）</div>` +
      `<div class="quota-pop-title">${escapeHtml(quota.group_name || ag.name)}</div>` +
      `<div class="quota-pop-rows">${rows.join("")}</div>`;
  } else {
    pop.innerHTML =
      `<div class="quota-pop-label">用量</div>` +
      `<div class="quota-pop-title">${escapeHtml(ag.name)}</div>` +
      `<div class="quota-pop-note">${escapeHtml(quota?.note || "暂未获取到额度信息")}</div>`;
  }
  pop.classList.remove("hidden");
  const rect = anchor.getBoundingClientRect();
  const pw = pop.offsetWidth || 248;
  const ph = pop.offsetHeight || 110;
  let left = rect.right + 10;
  if (left + pw > window.innerWidth - 12) left = Math.max(12, rect.left - pw - 10);
  let top = rect.top - 10;
  if (top + ph > window.innerHeight - 12) top = Math.max(12, window.innerHeight - ph - 12);
  pop.style.left = `${Math.round(left)}px`;
  pop.style.top = `${Math.round(top)}px`;
}

function hideQuotaPopover() {
  $("quotaPopover")?.classList.add("hidden");
}

async function refreshQuotas(force = false, toast = false) {
  const data = await api("/api/quotas" + (force ? "?refresh=1" : ""));
  state.quotas = data.quotas || {};
  if (state.session) renderRoster();
  if (toast) showToast("额度信息已刷新");
}

async function runCliTest(ag, btn) {
  btn.disabled = true;
  const oldText = btn.textContent;
  btn.textContent = "测中…";
  try {
    const resp = await api(`/api/cli/${ag.id}/test`, {
      method: "POST",
      body: JSON.stringify({ model: ag.model || "", reasoning_effort: ag.reasoning_effort || "" }),
    });
    state.cli = resp.cli || state.cli;
    renderRoster();
    const r = resp.result;
    if (r.ok) {
      showToast(`${ag.name} 连接正常（${(r.last_test_ms / 1000).toFixed(1)}s，返回模型：${r.reported_model}）`);
    } else {
      showToast(`${ag.name} ${r.status_label}：${r.message || r.last_error}`);
    }
  } catch (err) {
    showToast(`测试失败：${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = oldText;
  }
}

function renderRoster() {
  const wrap = $("agentRoster");
  const chips = $("mentionChips");
  wrap.innerHTML = "";
  chips.innerHTML = "";
  if (!state.session) return;

  if (state.session.agents.some((a) => a.enabled)) {
    const allChip = document.createElement("button");
    allChip.type = "button";
    allChip.className = "mention-chip mention-chip-all";
    allChip.textContent = "@all";
    allChip.title = "点名让所有已启用模型回应";
    allChip.addEventListener("click", () => {
      const ta = $("messageInput");
      state.replyTo = "";
      renderReply();
      if (!/(?:^|\s)@all(?=\s|$)/i.test(ta.value)) {
        ta.value = `@all ${ta.value.replace(/^\s+/, "")}`;
      }
      ta.focus();
      autoResizeTextarea();
      refreshPlan();
    });
    chips.appendChild(allChip);
  }

  for (const ag of state.session.agents) {
    const cliInfo = state.cli[ag.id] || { available: false, status: "not_found", status_label: "未安装" };
    const modelList = state.models[ag.id] || [{ id: "", label: "跟随 CLI 默认" }];
    const isCodex = ag.cli === "codex";
    const effortHtml = isCodex
      ? `<select class="roster-effort-select" title="Codex 推理强度">${buildOptionsHtml(state.codexEfforts, ag.reasoning_effort || "")}</select>`
      : "";

    const tooltipLines = [
      `软件: ${ag.name} (${ag.cli})`,
      `版本: ${cliInfo.version || "未知"}`,
      `调用: ${cliInfo.invocation || ag.invocation || ""}`,
      `路径: ${cliInfo.path || "未找到"}`,
      `状态: ${cliInfo.status_label}`,
    ];
    tooltipLines.push(`权限: ${state.access[ag.cli] || "由 CLI 设置决定"}`);
    if (cliInfo.reported_model) tooltipLines.push(`最近返回模型: ${cliInfo.reported_model}`);
    if (cliInfo.last_error) tooltipLines.push(`最近错误: ${cliInfo.last_error}`);

    const vendorShort = (ag.vendor || "").replace(/\s*\(via agy\)/i, "");
    const subLabel = ag.role ? `${ag.role} · ${vendorShort}` : vendorShort;
    const tint = agentColor(ag.id, ag.color);

    const quota = state.quotas[ag.id] || null;
    const weeklyPct = quota?.available && quota.weekly ? quota.weekly.remaining_percent : null;
    const hasQuota = typeof weeklyPct === "number";
    const quotaLabel = hasQuota ? `${weeklyPct}%` : "--";
    const quotaAria = hasQuota ? `${ag.name} 周剩余额度 ${weeklyPct}%，点击刷新` : `${ag.name} 周额度暂不可用`;

    const card = document.createElement("div");
    card.className = `roster-card ${ag.enabled ? "" : "disabled"}`;
    card.innerHTML = `
      <div class="roster-card-top">
        <div class="roster-avatar" style="background:${escapeHtml(tint)}" title="${escapeHtml(tooltipLines.join("\n"))}">
          ${escapeHtml(ag.avatar)}
          <span class="status-dot ${escapeHtml(cliInfo.status || "")}"></span>
        </div>
        <div class="roster-info" title="${escapeHtml(tooltipLines.join("\n"))}">
          <div class="roster-name-row">
            <span class="roster-name">${escapeHtml(ag.name)}</span>
            <span class="roster-status-pill ${escapeHtml(cliInfo.status || "")}">${escapeHtml(cliInfo.status_label || "未检测")}</span>
          </div>
          <div class="roster-sub" title="${escapeHtml(subLabel)}">${escapeHtml(subLabel)}</div>
        </div>
        <button type="button" class="quota-ring-btn ${hasQuota ? "" : "empty"}" aria-label="${escapeHtml(quotaAria)}">
          <span class="quota-pct">${escapeHtml(quotaLabel)}</span>
          ${buildQuotaSvg(weeklyPct, 16)}
        </button>
        <input type="checkbox" class="toggle-switch" ${ag.enabled ? "checked" : ""} aria-label="${escapeHtml(ag.name)}" title="开启/关闭该成员" />
      </div>
      <div class="roster-model-row">
        <select class="roster-model-select" aria-label="${escapeHtml(ag.name)} 模型" title="指定本次运行时使用的模型（与 Agent 软件本身分开）">
          ${buildOptionsHtml(modelList, ag.model || "")}
        </select>
        ${effortHtml}
      </div>
    `;

    card.querySelector(".toggle-switch").addEventListener("change", handle((e) =>
      saveAgents([{ id: ag.id, enabled: e.target.checked }])
    ));
    card.querySelector(".roster-model-select").addEventListener("change", handle((e) =>
      saveAgents([{ id: ag.id, model: e.target.value }])
    ));
    if (isCodex) {
      card.querySelector(".roster-effort-select").addEventListener("change", handle((e) =>
        saveAgents([{ id: ag.id, reasoning_effort: e.target.value }])
      ));
    }

    const quotaBtn = card.querySelector(".quota-ring-btn");
    quotaBtn.addEventListener("mouseenter", () => showQuotaPopover(quotaBtn, ag, state.quotas[ag.id]));
    quotaBtn.addEventListener("focus", () => showQuotaPopover(quotaBtn, ag, state.quotas[ag.id]));
    quotaBtn.addEventListener("mouseleave", hideQuotaPopover);
    quotaBtn.addEventListener("blur", hideQuotaPopover);
    quotaBtn.addEventListener("click", handle(async () => {
      hideQuotaPopover();
      await refreshQuotas(true, true);
    }));

    card.addEventListener("contextmenu", (e) => {
      e.preventDefault();
      hideQuotaPopover();
      showAgentContextMenu(e.clientX, e.clientY, ag);
    });

    wrap.appendChild(card);

    if (!ag.enabled) continue;
    const mentionTag = `@${ag.name}`;
    const chip = document.createElement("button");
    chip.className = "mention-chip";
    chip.textContent = mentionTag;
    chip.title = `点名让 ${ag.name} 回应`;
    chip.addEventListener("click", () => {
      const ta = $("messageInput");
      const prefix = `${mentionTag} `;
      state.replyTo = "";
      renderReply();
      if (!ta.value.includes(prefix)) ta.value = prefix + ta.value;
      ta.focus();
      autoResizeTextarea();
      refreshPlan();
    });
    chips.appendChild(chip);
  }
  renderSummaryControls();
  refreshPlan();
}

function fallbackContextWindow(msg) {
  if (typeof msg.context_window === "number" && msg.context_window > 0) return msg.context_window;
  if (msg.sender_id === "codex") return 1000000;
  const raw = String(msg.reported_model || msg.requested_model || "").toLowerCase().split(" ")[0];
  if (raw.startsWith("gpt-6.2-sol") || raw.startsWith("gpt-6.1-sol") || raw.startsWith("gpt-6.1-terra")) return 1000000;
  if (raw.startsWith("gpt-6") || raw.startsWith("gpt-5")) return 272000;
  if (raw.startsWith("gemini-4") || raw.startsWith("gemini-3") || raw.startsWith("claude-opus-5") || raw.startsWith("claude-sonnet-5")) return 1000000;
  if (raw.startsWith("kimi-") || raw.startsWith("hy4") || raw.startsWith("hy3")) return 256000;
  if (raw.startsWith("glm-") || raw.startsWith("claude-")) return 200000;
  if (raw.startsWith("deepseek-")) return 128000;
  if (msg.sender_id === "antigravity" || msg.sender_id === "summarizer") return 1000000;
  if (msg.sender_id === "codebuddy") return 256000;
  return 0;
}

function resolveContextPercent(msg) {
  if (typeof msg.context_percent === "number" && Number.isFinite(msg.context_percent)) {
    return msg.context_percent;
  }
  if (typeof msg.total_tokens === "number" && Number.isFinite(msg.total_tokens) && msg.total_tokens > 0) {
    const win = fallbackContextWindow(msg);
    if (win > 0) return Math.min(100, (msg.total_tokens * 100) / win);
  }
  return null;
}

function formatContextPercent(msg) {
  const pct = resolveContextPercent(msg);
  if (pct !== null) {
    return pct > 0 && pct < 0.1 ? "<0.1%" : `${pct.toFixed(1)}%`;
  }
  return msg.streaming ? "计算中…" : "未报告";
}

function formatDuration(msg) {
  if (typeof msg.duration_sec === "number" && Number.isFinite(msg.duration_sec)) {
    return `${msg.duration_sec.toFixed(1)}s`;
  }
  if (msg.streaming && msg.started_at) {
    return `${Math.max(0, Math.floor(Date.now() / 1000 - msg.started_at))}s`;
  }
  return "--";
}

function buildMetricsHtml(msg) {
  const win = fallbackContextWindow(msg);
  const exactTitle = typeof msg.total_tokens === "number" && msg.total_tokens > 0 && win > 0
    ? ` title="${escapeHtml((msg.total_tokens / 1e6).toFixed(3))}M / ${escapeHtml((win / 1e6).toFixed(2))}M tokens"`
    : "";
  return `<span class="msg-metric"${exactTitle}>上下文 ${escapeHtml(formatContextPercent(msg))}</span>` +
    `<span class="msg-metric-sep" aria-hidden="true">·</span>` +
    `<span class="msg-metric">用时 ${escapeHtml(formatDuration(msg))}</span>`;
}

function syncStreamDurationTimer() {
  if (state.streams.size > 0) {
    if (!state.streamDurTimer) {
      state.streamDurTimer = setInterval(() => {
        for (const [id, msg] of state.streams) {
          const row = messageRow(id);
          const slot = row?.querySelector(".msg-metrics-slot");
          if (slot) slot.innerHTML = buildMetricsHtml(msg);
        }
      }, 1000);
    }
  } else if (state.streamDurTimer) {
    clearInterval(state.streamDurTimer);
    state.streamDurTimer = null;
  }
}

function nearBottom() {
  const stream = $("chatStream");
  return stream.scrollHeight - stream.clientHeight - stream.scrollTop < 80;
}

function keepBottom(follow) {
  if (follow) {
    const stream = $("chatStream");
    stream.scrollTop = stream.scrollHeight;
  }
}

function messageRow(id) {
  return $("messagesContainer").querySelector('.msg-row[data-id="' + CSS.escape(id) + '"]');
}

function findMessage(id) {
  return state.streams.get(id) || state.session?.messages.find((m) => m.id === id);
}

function hasAnswer() {
  return state.session?.messages.some((m) => m.sender_type === "agent" && !m.is_summary && !m.error && m.content?.trim());
}

function messageCard(msg, previousOpen) {
  const row = document.createElement("div");
  const grouped = msg.stage === "blind" && msg.run_id;
  const human = msg.sender_type === "human";
  row.className = "msg-row " + (human ? "human" : "agent") + (grouped ? " compared" : "");
  row.dataset.id = msg.id;
  if (grouped) row.style.order = state.session.agents.findIndex((a) => a.id === msg.sender_id);

  const note = msg.note ? '<span class="message-note">' + escapeHtml(msg.note) + '</span>' : "";
  const time = '<span class="msg-time">' + escapeHtml(msg.timestamp || "") +
    (msg.duration_sec ? ' · ' + escapeHtml(msg.duration_sec) + 's' : '') + '</span>';
  const copy = '<button class="msg-copy-btn" data-msg-action="copy">复制</button>';
  if (human) {
    const quote = msg.reply_to ? '<button class="message-quote" data-msg-action="jump">' +
      escapeHtml("@"+msg.reply_name + " · " + msg.reply_excerpt) + '</button>' : "";
    const atts = renderMessageAttachments(msg.attachments);
    row.innerHTML = '<div class="msg-body-wrap"><div class="msg-header">' + copy + note + time +
      '<span class="msg-name">我</span></div><div class="msg-card">' + quote + atts + escapeHtml(msg.content) + '</div></div>';
    return row;
  }

  const metrics = '<span class="msg-metrics-slot">' + buildMetricsHtml(msg) + '</span>';
  const name = '<span class="msg-name">' + escapeHtml(msg.sender_name || "Agent") + '</span>';
  const stageStyle = msg.is_summary ? "stage3" : (msg.stage_label?.includes("互评") ? "stage2" : "");
  const stage = msg.stage_label && !grouped
    ? '<span class="msg-stage-pill ' + stageStyle + '">' + escapeHtml(msg.stage_label) + '</span>' : "";
  const role = msg.sender_role && !msg.is_summary ? '<span class="msg-role-pill">' + escapeHtml(msg.sender_role) + '</span>' : "";
  const progress = msg.streaming ? '<span class="message-note">生成中</span>' :
    msg.error ? '<span class="message-note unfinished">未完成</span>' : "";
  const error = msg.error ? '<div class="turn-error">' + escapeHtml(msg.error_detail || "调用失败") + '</div>' : "";
  const text = msg.streaming
    ? escapeHtml(msg.content || "正在等待输出…")
    : renderMarkdown(msg.content);
  const card = '<div class="msg-card markdown-body' + (msg.streaming ? ' streaming' : '') +
    (msg.error ? ' error' : '') + (msg.is_summary ? ' summary-card' : '') +
    '"><div class="msg-content">' + text + '</div>' + error + '</div>';
  const reply = !msg.streaming && !msg.error ? '<button class="message-action" data-msg-action="reply">追问这位</button>' : "";
  const retry = msg.can_retry ? '<button class="message-action" data-msg-action="retry">只重试这位</button>' : "";
  const actions = '<div class="message-actions">' + copy + reply + retry + '</div>';
  const color = agentColor(msg.sender_id, msg.color);
  if (grouped) {
    row.innerHTML = '<details' + ((previousOpen ?? !compactView.matches) ? ' open' : '') +
      '><summary><div class="compare-head-row"><span class="compare-name">' +
      '<span class="compare-dot" style="background:' + color + '" aria-hidden="true"></span>' +
      name + progress + '</span>' + ICON_CHEVRON + '</div><div class="compare-meta">' +
      metrics + '</div></summary>' + card + actions + note + '</details>';
  } else {
    row.innerHTML = '<div class="msg-avatar" style="background:' + color + '">' + escapeHtml(msg.avatar || "A") +
      '</div><div class="msg-body-wrap"><div class="msg-header-stack"><div class="msg-header">' +
      name + role + stage + progress + note + '</div><div class="msg-submetrics">' + metrics +
      '</div></div>' + card + actions + '</div>';
  }
  return row;
}

function upsertRow(msg, previousOpen) {
  const existing = messageRow(msg.id);
  const row = messageCard(msg, existing?.querySelector("details")?.open ?? previousOpen);
  if (existing) {
    existing.replaceWith(row);
    return;
  }

  const container = $("messagesContainer");
  if (msg.stage === "blind" && msg.run_id) {
    let group = container.querySelector('[data-batch="' + CSS.escape(msg.run_id) + '"]');
    if (!group) {
      group = document.createElement("section");
      group.className = "answer-set";
      group.dataset.batch = msg.run_id;
      group.innerHTML = '<div class="answer-set-head"><h3>独立盲答</h3><span class="answer-set-rule" aria-hidden="true"></span></div><div class="answer-grid"></div>';
      container.append(group);
    }
    group.querySelector(".answer-grid").append(row);
  } else {
    container.append(row);
  }
}

function renderMessages(preserveView = false) {
  const container = $("messagesContainer");
  const follow = !preserveView || nearBottom();
  const y = $("chatStream").scrollTop;
  const open = new Map([...container.querySelectorAll(".compared")].map((row) => [
    row.dataset.id, row.querySelector("details").open,
  ]));
  container.replaceChildren();
  const combined = new Map(state.session.messages.filter((m) => m.sender_type !== "summary").map((m) => [m.id, m]));
  for (const [id, msg] of state.streams) combined.set(id, msg);
  for (const msg of combined.values()) upsertRow(msg, open.get(msg.id));
  $("emptyState").classList.toggle("hidden", Boolean(combined.size));
  if (follow) keepBottom(true);
  else $("chatStream").scrollTop = y;
}

function showMessage(msg) {
  const follow = nearBottom();
  upsertRow(msg);
  $("emptyState").classList.add("hidden");
  keepBottom(follow);
}

function flushDeltas() {
  state.paintFrame = 0;
  const follow = nearBottom();
  for (const id of state.pendingPaint) {
    const msg = state.streams.get(id);
    const row = messageRow(id);
    if (!row || !msg) continue;
    row.querySelector(".msg-content").textContent = msg.content;
    const slot = row.querySelector(".msg-metrics-slot");
    if (slot) slot.innerHTML = buildMetricsHtml(msg);
  }
  state.pendingPaint.clear();
  keepBottom(follow);
}

function renderHeader() {
  const title = $("roomTitleInput");
  if (document.activeElement !== title) title.value = state.session.title;
  const badge = $("badgeHasSummary");
  badge.classList.toggle("hidden", !state.session.summary?.trim());
  badge.textContent = state.session.summary_stale ? "总结后有新发言" : "已总结";
}

function renderRunState() {
  const run = state.runState;
  const stop = $("btnStop");
  stop.classList.toggle("hidden", !run.running);
  stop.disabled = run.phase === "stopping";
  stop.textContent = stop.disabled ? "正在停止…" : "停止";
  $("liveDot").classList.toggle("hidden", !run.running);
  $("liveStatus").classList.toggle("hidden", !run.label);
  $("liveText").textContent = run.label || "";
  clearInterval(state.liveTimer);
  const elapsed = $("liveElapsed");
  elapsed.textContent = "";
  if (run.running && run.started_at) {
    const tick = () => { elapsed.textContent = Math.max(0, Math.floor(Date.now() / 1000 - run.started_at)) + "s"; };
    tick();
    state.liveTimer = setInterval(tick, 1000);
  }

  $("btnContinue").disabled = Boolean(run.running || !state.session?.messages.length || state.submitting);
  $("btnRunSynthesize").disabled = Boolean(run.running || !hasAnswer() || !$("synthesizerSelect").value);
  for (const button of $("messagesContainer").querySelectorAll('[data-msg-action="retry"]')) {
    button.disabled = Boolean(run.running || state.submitting);
  }
}

function syncModeUI() {
  const debate = $("modeSelect").value === "debate";
  $("roundsLabel").textContent = debate ? "互评" : "轮数";
  $("btnContinue").textContent = debate ? "继续互评" : "再讨论 1 轮";
  refreshPlan();
}

async function refreshStatus(force = false) {
  const data = await api("/api/status" + (force ? "?refresh=1" : ""));
  state.cli = data.cli || {};
  state.models = data.models || {};
  state.quotas = data.quotas || {};
  state.codexEfforts = data.codex_efforts || [];
  state.access = data.access || {};
  if (state.session) renderRoster();
}

async function refreshSessions(choose = false) {
  const data = await api("/api/sessions");
  state.sessions = data.sessions || [];
  renderSessions();
  if (choose && !state.sessions.some((s) => s.id === state.currentSessionId)) {
    const recent = sessionStorage.getItem("agent-group-chat:last-session");
    const selected = state.sessions.find((s) => s.id === recent) || state.sessions[0];
    if (selected) await loadSession(selected.id);
  }
}

async function loadSession(id) {
  const load = { id, events: [] };
  state.loading = load;
  updateSendButton();
  try {
    const { session } = await api("/api/sessions/" + id);
    if (state.loading !== load) return;
    const prevSessionId = state.currentSessionId;
    const switched = id !== prevSessionId;
    if (switched) {
      if (prevSessionId) state.drafts.set(prevSessionId, {
        text: $("messageInput").value, replyTo: state.replyTo, attachments: state.attachments.slice(),
      });
      const draft = state.drafts.get(id);
      $("messageInput").value = draft?.text || "";
      state.replyTo = draft?.replyTo || "";
      state.attachments = (draft?.attachments || []).slice();
      $("rolesModal").classList.add("hidden");
      $("exportModal").classList.add("hidden");
      setSidebar(false);
    }
    state.currentSessionId = id;
    sessionStorage.setItem("agent-group-chat:last-session", id);
    state.session = session;
    if (switched && session.unread) {
      session.unread = false;
      const summaryItem = state.sessions.find((item) => item.id === id);
      if (summaryItem) summaryItem.unread = false;
      post("unread", { unread: false }, id).catch(() => {});
    }
    state.runState = session.run_state || {};
    state.eventSeq = session.event_seq || 0;
    state.streams = new Map((session.streaming || []).map((msg) => [msg.id, msg]));
    syncStreamDurationTimer();
    renderSessions();
    renderHeader();
    if (prevSessionId && switched && !(session.messages || []).length && !state.streams.size) {
      renderStarterChips();
    }
    renderMessages(!switched);
    renderReply();
    renderAttachments();
    renderRoster();
    renderRunState();
    renderSummaryPreview();
    autoResizeTextarea();
  } finally {
    if (state.loading === load) {
      state.loading = null;
      for (const [event, data] of load.events) applyEvent(event, data);
      refreshPlan(true);
    }
  }
}

function currentRounds() {
  const raw = $("roundsSelect")?.value;
  const parsed = Number(raw);
  if (Number.isInteger(parsed) && parsed >= 1 && parsed <= 20) return parsed;
  return state.roundsValue || 1;
}

function applyRoundsValue(n) {
  const num = Math.max(1, Math.min(20, Math.round(Number(n) || 1)));
  state.roundsValue = num;
  const sel = $("roundsSelect");
  if (!sel) return;
  let customOpt = sel.querySelector('option[data-custom-round="1"]');
  if (num <= 3) {
    if (customOpt) customOpt.remove();
    sel.value = String(num);
  } else {
    if (!customOpt) {
      customOpt = document.createElement("option");
      customOpt.dataset.customRound = "1";
      const triggerOpt = sel.querySelector('option[value="custom"]');
      sel.insertBefore(customOpt, triggerOpt);
    }
    customOpt.value = String(num);
    customOpt.textContent = `${num} 轮`;
    sel.value = String(num);
  }
  refreshPlan();
}

function openCustomRoundsModal() {
  const input = $("customRoundsInput");
  if (!input) return;
  input.value = String(state.roundsValue > 3 ? state.roundsValue : 4);
  $("customRoundsModal").classList.remove("hidden");
  requestAnimationFrame(() => {
    input.focus();
    input.select();
  });
}

function closeCustomRoundsModal(restore = true) {
  $("customRoundsModal")?.classList.add("hidden");
  if (restore) {
    const sel = $("roundsSelect");
    if (sel && sel.value === "custom") sel.value = String(state.roundsValue || 1);
  }
}

function submitCustomRounds() {
  const raw = Number($("customRoundsInput")?.value);
  if (!Number.isFinite(raw) || raw < 1 || raw > 20) {
    showToast("请输入 1 到 20 之间的整数轮次");
    $("customRoundsInput")?.focus();
    return;
  }
  closeCustomRoundsModal(false);
  applyRoundsValue(Math.round(raw));
}

function composerData() {
  return {
    content: $("messageInput").value.trim(),
    mode: $("modeSelect").value,
    rounds: currentRounds(),
    reply_to: state.replyTo,
    attachments: state.attachments.slice(),
  };
}

function updateSendButton() {
  const hasPayload = Boolean($("messageInput").value.trim() || state.attachments.length);
  $("btnSend").disabled = !state.plan || state.submitting || state.uploading || Boolean(state.loading) || !hasPayload;
  $("btnSendLabel").textContent = state.plan?.kind === "interject" ? "补充" : "发送";
  $("btnAttach").disabled = state.uploading || state.submitting;
}

function planInputSignature() {
  const text = $("messageInput").value;
  const mentions = (text.match(/@[\w\u4e00-\u9fa5-]+/g) || []).join(",");
  const enabled = (state.session?.agents || []).map((a) => `${a.id}:${a.enabled ? 1 : 0}`).join(",");
  return [
    state.currentSessionId || "",
    $("modeSelect").value,
    String(currentRounds()),
    state.replyTo || "",
    state.runState.running ? state.runState.phase || "run" : "idle",
    enabled,
    mentions,
  ].join("|");
}

function refreshPlan(force = false) {
  const sid = state.currentSessionId;
  if (!sid || state.loading) {
    updateSendButton();
    return;
  }
  const sig = planInputSignature();
  if (!force && state.plan && state.planSig === sig) {
    updateSendButton();
    return;
  }
  clearTimeout(state.planTimer);
  if (state.planRequest) state.planRequest.abort();
  state.plan = null;
  state.planSig = sig;
  updateSendButton();
  state.planTimer = setTimeout(async () => {
    const request = new AbortController();
    state.planRequest = request;
    try {
      const plan = await api("/api/sessions/" + sid + "/plan", {
        method: "POST", body: JSON.stringify(composerData()), signal: request.signal,
      });
      if (request.signal.aborted || state.currentSessionId !== sid) return;
      state.plan = plan;
      const count = plan.kind === "interject" ? "新增 0 次调用" : "预计 " + plan.calls + " 次调用";
      $("sendPlan").textContent = plan.detail + " · " + count;
    } catch (err) {
      if (request.signal.aborted) return;
      state.plan = null;
      state.planSig = "";
      $("sendPlan").textContent = err.message;
    }
    updateSendButton();
  }, 160);
}

async function sendMessage() {
  if ($("btnSend").disabled) return;
  const input = $("messageInput");
  const raw = input.value;
  const sid = state.currentSessionId;
  const body = { ...composerData(), expected_plan: state.plan.key };
  state.submitting = true;
  updateSendButton();
  try {
    await post("send", body, sid);
    if (state.currentSessionId === sid && input.value === raw && state.replyTo === body.reply_to) {
      input.value = "";
      state.replyTo = "";
      state.attachments = [];
      renderReply();
      renderAttachments();
      autoResizeTextarea();
    } else if (state.currentSessionId !== sid) {
      const draft = state.drafts.get(sid);
      if (draft?.text === raw && draft.replyTo === body.reply_to) state.drafts.delete(sid);
    }
  } catch (err) {
    showToast(err.message);
  } finally {
    state.submitting = false;
    renderRunState();
    refreshPlan(true);
  }
}

async function runAction(action, body = {}) {
  if (!state.session || state.loading || state.submitting || state.runState.running) return;
  state.submitting = true;
  renderRunState();
  updateSendButton();
  try { await post(action, body); }
  finally {
    state.submitting = false;
    renderRunState();
    refreshPlan(true);
  }
}

function renderReply() {
  const msg = findMessage(state.replyTo);
  $("replyBanner").classList.toggle("hidden", !msg);
  $("replyJump").textContent = msg ? "@" + msg.sender_name + " · " + msg.content.slice(0, 95) : "";
}

function jumpToMessage(id) {
  const row = messageRow(id);
  if (!row) return;
  const details = row.querySelector("details");
  if (details) details.open = true;
  row.scrollIntoView({ behavior: "smooth", block: "center" });
}

function escapeRegExp(s) {
  return String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function highlightTermsHtml(text, terms, cls = "search-hit") {
  const raw = String(text || "");
  const cleanTerms = (terms || []).filter(Boolean);
  if (!cleanTerms.length) return escapeHtml(raw);
  const sorted = [...new Set(cleanTerms)].sort((a, b) => b.length - a.length);
  const re = new RegExp(`(${sorted.map(escapeRegExp).join("|")})`, "gi");
  let out = "";
  let last = 0;
  for (const m of raw.matchAll(re)) {
    const idx = m.index ?? 0;
    if (idx > last) out += escapeHtml(raw.slice(last, idx));
    out += `<mark class="${cls}">${escapeHtml(m[0])}</mark>`;
    last = idx + m[0].length;
  }
  if (last < raw.length) out += escapeHtml(raw.slice(last));
  return out;
}

function formatRelativeTime(ts) {
  if (!ts) return "";
  const dt = new Date(String(ts).replace(" ", "T"));
  if (Number.isNaN(dt.getTime())) return String(ts).slice(5, 16);
  const diffSec = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000));
  if (diffSec < 60) return "刚刚";
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h`;
  const days = Math.floor(diffSec / 86400);
  if (days < 30) return `${days}d`;
  return String(ts).slice(0, 10);
}

const searchState = {
  scope: "all",
  timer: null,
  reqId: 0,
  data: null,
  selectedIdx: 0,
  codeMap: new Map(),
};

function clearMessageKeywordMarks() {
  clearTimeout(clearMessageKeywordMarks._t1);
  clearTimeout(clearMessageKeywordMarks._t2);
  document.querySelectorAll("mark.msg-keyword-mark").forEach((mark) => {
    const parent = mark.parentNode;
    if (!parent) return;
    parent.replaceChild(document.createTextNode(mark.textContent || ""), mark);
    parent.normalize();
  });
}

function highlightKeywordInRow(row, terms) {
  clearMessageKeywordMarks();
  const cleanTerms = (terms || []).filter(Boolean);
  if (!row || !cleanTerms.length) return null;
  const target = row.querySelector(".msg-content") || row;
  const sorted = [...new Set(cleanTerms)].sort((a, b) => b.length - a.length);
  const re = new RegExp(`(${sorted.map(escapeRegExp).join("|")})`, "gi");
  const walker = document.createTreeWalker(target, NodeFilter.SHOW_TEXT);
  const nodes = [];
  let node;
  while ((node = walker.nextNode())) {
    if (node.nodeValue && re.test(node.nodeValue)) {
      re.lastIndex = 0;
      nodes.push(node);
    }
  }
  let firstMark = null;
  for (const textNode of nodes) {
    const val = textNode.nodeValue;
    re.lastIndex = 0;
    const frag = document.createDocumentFragment();
    let last = 0;
    let matched = false;
    for (const m of val.matchAll(re)) {
      matched = true;
      const idx = m.index ?? 0;
      if (idx > last) frag.appendChild(document.createTextNode(val.slice(last, idx)));
      const mark = document.createElement("mark");
      mark.className = "msg-keyword-mark";
      mark.textContent = m[0];
      if (!firstMark) firstMark = mark;
      frag.appendChild(mark);
      last = idx + m[0].length;
    }
    if (matched) {
      if (last < val.length) frag.appendChild(document.createTextNode(val.slice(last)));
      textNode.parentNode?.replaceChild(frag, textNode);
    }
  }
  if (firstMark) {
    clearMessageKeywordMarks._t1 = setTimeout(() => {
      document.querySelectorAll("mark.msg-keyword-mark").forEach((m) => m.classList.add("fading"));
    }, 4200);
    clearMessageKeywordMarks._t2 = setTimeout(clearMessageKeywordMarks, 4900);
  }
  return firstMark;
}

async function jumpToSearchResult(sessionId, messageId, terms) {
  closeSearchModal();
  if (sessionId && sessionId !== state.currentSessionId) {
    await loadSession(sessionId);
  }
  if (!messageId) return;
  requestAnimationFrame(() => {
    const row = messageRow(messageId);
    if (!row) return;
    const details = row.querySelector("details");
    if (details) details.open = true;
    const firstMark = highlightKeywordInRow(row, terms);
    (firstMark || row).scrollIntoView({ behavior: "smooth", block: "center" });
  });
}

function openSearchModal() {
  hideAgentContextMenu();
  hideSessionContextMenu();
  hideQuotaPopover();
  closeThemePopover(true);
  $("searchModal").classList.remove("hidden");
  const input = $("searchInput");
  input.focus();
  input.select();
  runHistorySearch(true);
}

function closeSearchModal() {
  $("searchModal")?.classList.add("hidden");
  clearTimeout(searchState.timer);
}

function updateSearchSelection(nextIdx) {
  const items = [...$("searchResultsBody").querySelectorAll("[data-search-nav]")];
  if (!items.length) {
    searchState.selectedIdx = 0;
    return;
  }
  searchState.selectedIdx = ((nextIdx % items.length) + items.length) % items.length;
  items.forEach((el, idx) => {
    const active = idx === searchState.selectedIdx;
    el.classList.toggle("selected", active);
    if (active) el.scrollIntoView({ block: "nearest" });
  });
}

function renderSearchResults(data) {
  searchState.data = data;
  searchState.codeMap.clear();
  const terms = data.terms || [];
  const hasQuery = Boolean((data.query || "").trim());
  const sessions = data.sessions || [];
  const matches = data.matches || [];
  const counts = data.counts || { all: 0, text: 0, code: 0 };

  $("btnClearSearch").classList.toggle("hidden", !hasQuery);

  const sessionsList = $("searchSessionsList");
  const chatIcon = '<svg class="search-session-icon" width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3 4.25A1.5 1.5 0 014.5 2.75h7A1.5 1.5 0 0113 4.25v5.5a1.5 1.5 0 01-1.5 1.5H6.25L3.5 13.5v-2.25A1.5 1.5 0 013 10.1V4.25z" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>';

  sessionsList.innerHTML = sessions.map((s) => `
    <button type="button" class="search-session-row" data-search-nav="1" data-sid="${escapeHtml(s.id)}" data-mid="${escapeHtml(s.first_message_id || "")}">
      ${chatIcon}
      <div class="search-session-main">
        <div class="search-session-top">
          <span class="search-session-title">${highlightTermsHtml(s.title, terms, "search-hit-link")}</span>
          <span class="search-session-count">${s.message_count} 条发言</span>
        </div>
        <div class="search-session-preview">${highlightTermsHtml(s.preview || "", terms, "search-hit-link")}</div>
      </div>
      <span class="search-session-time">${escapeHtml(formatRelativeTime(s.updated_at))}</span>
    </button>
  `).join("");
  $("searchSessionsSection").classList.toggle("hidden", !sessions.length);

  const showMatches = hasQuery && (counts.all > 0);
  $("searchMatchesSection").classList.toggle("hidden", !showMatches);
  $("searchMatchesCount").textContent = String(counts.all);

  document.querySelectorAll("#searchFilterGroup .search-filter-btn").forEach((btn) => {
    const sc = btn.dataset.searchScope;
    const active = sc === searchState.scope;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
    if (sc === "all") btn.textContent = "全部";
    else if (sc === "text") btn.textContent = counts.text ? `正文 (${counts.text})` : "正文";
    else if (sc === "code") btn.textContent = counts.code ? `代码与命令 (${counts.code})` : "代码与命令";
  });

  const matchesList = $("searchMatchesList");
  if (showMatches) {
    if (!matches.length) {
      matchesList.innerHTML = `<div class="search-empty" style="padding:20px">当前筛选下没有匹配内容</div>`;
    } else {
      matchesList.innerHTML = matches.map((m, idx) => {
        const isCode = m.kind === "code";
        const codeKey = `c_${idx}`;
        if (isCode && m.code_block) searchState.codeMap.set(codeKey, m.code_block);
        const roleCls = m.sender_type === "human" ? "human" : "agent";
        return `
          <div class="search-match-card" role="button" tabindex="0" data-search-nav="1" data-sid="${escapeHtml(m.session_id)}" data-mid="${escapeHtml(m.message_id)}">
            <div class="search-match-meta">
              <div class="search-match-meta-left">
                <span class="search-match-session">${escapeHtml(m.session_title)}</span>
                <span class="search-role-pill ${roleCls}">#${m.message_index} ${escapeHtml(m.role_tag)}</span>
              </div>
              ${isCode ? `<button type="button" class="search-copy-code-btn" data-copy-code="${codeKey}">复制代码</button>` : ""}
            </div>
            ${isCode
              ? `<pre class="search-match-code">${highlightTermsHtml(m.snippet, terms, "search-hit")}</pre>`
              : `<div class="search-match-snippet">${highlightTermsHtml(m.snippet, terms, "search-hit")}</div>`}
          </div>
        `;
      }).join("");
    }
  } else {
    matchesList.innerHTML = "";
  }

  const isEmpty = !sessions.length && !showMatches;
  const emptyEl = $("searchEmptyState");
  emptyEl.classList.toggle("hidden", !isEmpty);
  emptyEl.textContent = hasQuery ? `未找到包含「${data.query}」的历史记录` : "暂无历史群聊记录";

  searchState.selectedIdx = 0;
  updateSearchSelection(0);
}

function runHistorySearch(immediate = false) {
  clearTimeout(searchState.timer);
  const exec = async () => {
    const reqId = ++searchState.reqId;
    const q = $("searchInput")?.value.trim() || "";
    const params = new URLSearchParams({ q, scope: searchState.scope, limit: "80" });
    try {
      const data = await api(`/api/search?${params.toString()}`);
      if (reqId !== searchState.reqId) return;
      renderSearchResults(data);
    } catch (err) {
      if (reqId === searchState.reqId) showToast(err.message);
    }
  };
  if (immediate) exec();
  else searchState.timer = setTimeout(exec, 90);
}

async function saveAgents(agents) {
  const sid = state.currentSessionId;
  try {
    const body = agents ? { agents } : {};
    const { session } = await post(agents ? "agents" : "agents/reset", body, sid);
    if (state.currentSessionId === sid && session.event_seq >= state.eventSeq) {
      state.session.agents = session.agents;
      renderRoster();
    }
  } catch (err) {
    if (state.currentSessionId === sid) renderRoster();
    throw err;
  }
}

function openRolesModal() {
  if (!state.session) return;
  const wrap = $("roleEditors");
  wrap.replaceChildren();
  for (const ag of state.session.agents) {
    const card = document.createElement("div");
    card.className = "role-card";
    card.dataset.id = ag.id;
    const removeBtn = ag.is_custom
      ? '<button type="button" class="btn-remove-agent">移除</button>'
      : "";
    card.innerHTML = '<div class="role-card-head"><strong>' + escapeHtml(ag.name) +
      '</strong><input class="role-input" value="' + escapeHtml(ag.role || "") +
      '" placeholder="可选角色标签" aria-label="角色标签">' +
      '<button type="button" class="btn-test-cli">测试连接</button>' + removeBtn + '</div>' +
      '<textarea class="prompt-input" placeholder="可选附加提示词" aria-label="附加提示词">' +
      escapeHtml(ag.system_prompt || "") + '</textarea>';
    card.querySelector(".btn-test-cli").onclick = () => runCliTest(ag, card.querySelector(".btn-test-cli"));
    if (ag.is_custom) {
      card.querySelector(".btn-remove-agent").onclick = handle(async () => {
        if (!confirm(`确定移除自定义 Agent「${ag.name}」吗？`)) return;
        const resp = await api(`/api/agents/custom/${ag.id}`, { method: "DELETE" });
        state.cli = resp.cli || state.cli;
        state.models = resp.models || state.models;
        state.session.agents = state.session.agents.filter((item) => item.id !== ag.id);
        renderRoster();
        openRolesModal();
        showToast(`已移除 ${ag.name}`);
      });
    }
    wrap.append(card);
  }
  $("rolesModal").classList.remove("hidden");
}

const IMPORT_PRESETS = {
  claude: { vendor: "Anthropic", avatar: "CC", color: "#6B4E3D" },
  gemini: { vendor: "Google", avatar: "Gm", color: "#2563EB" },
  codex: { vendor: "OpenAI", avatar: "X", color: "#1F6E52" },
  agy: { vendor: "Google", avatar: "A", color: "#2457A6" },
  codebuddy: { vendor: "腾讯", avatar: "C", color: "#B35C1E" },
  qwen: { vendor: "Alibaba", avatar: "Qw", color: "#0E7490" },
  opencode: { vendor: "OpenCode", avatar: "OC", color: "#334155" },
  aider: { vendor: "Aider", avatar: "Ai", color: "#15803D" },
  copilot: { vendor: "GitHub", avatar: "Cp", color: "#24292F" },
  kiro: { vendor: "AWS", avatar: "Kr", color: "#9A3412" },
  ollama: { vendor: "Ollama 本地", avatar: "Ol", color: "#52525B" },
  custom: { vendor: "本地 CLI", avatar: "CL", color: "#4A5568" },
};

function syncImportPreset() {
  const cli = $("impCli").value;
  const preset = IMPORT_PRESETS[cli] || IMPORT_PRESETS.custom;
  if (!$("impVendor").dataset.edited) $("impVendor").value = preset.vendor;
  if (!$("impAvatar").dataset.edited) $("impAvatar").value = preset.avatar;
  $("impColor").value = preset.color;
}

function openImportModal() {
  $("impName").value = "";
  $("impCli").value = "claude";
  $("impVendor").dataset.edited = "";
  $("impAvatar").dataset.edited = "";
  $("impExecutable").value = "";
  $("impModel").value = "";
  $("impExtraArgs").value = "";
  syncImportPreset();
  $("btnBrowseExe").classList.toggle("hidden", !window.pywebview?.api?.pick_executable);
  $("importModal").classList.remove("hidden");
  $("impName").focus();
}

function formatBytes(bytes) {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function renderMessageAttachments(attachments) {
  if (!Array.isArray(attachments) || !attachments.length) return "";
  const items = attachments.map((att) => {
    const name = escapeHtml(att.name || "附件");
    const url = escapeHtml(att.url || "");
    if (att.kind === "image" && url) {
      return `<a class="msg-att-img-link" href="${url}" target="_blank" rel="noopener" title="${name}">` +
        `<img class="msg-att-img" src="${url}" alt="${name}" loading="lazy" /></a>`;
    }
    return `<div class="msg-att-doc" title="${name}">${ICON_DOC}<span>${name}</span></div>`;
  });
  return `<div class="msg-attachments">${items.join("")}</div>`;
}

function renderAttachments() {
  const bar = $("attachmentBar");
  if (!bar) return;
  bar.replaceChildren();
  bar.classList.toggle("hidden", !state.attachments.length);
  for (const att of state.attachments) {
    const chip = document.createElement("div");
    chip.className = "att-chip";
    const preview = att.kind === "image" && att.url
      ? `<img class="att-thumb" src="${escapeHtml(att.url)}" alt="${escapeHtml(att.name)}" />`
      : `<span class="att-doc-icon">${ICON_DOC}</span>`;
    chip.innerHTML = `${preview}<div class="att-meta"><span class="att-name" title="${escapeHtml(att.name)}">${escapeHtml(att.name)}</span>` +
      `<span class="att-size">${escapeHtml(formatBytes(att.size))}</span></div>` +
      `<button type="button" class="att-remove" aria-label="移除 ${escapeHtml(att.name)}">${ICON_CLOSE_SM}</button>`;
    chip.querySelector(".att-remove").onclick = () => {
      state.attachments = state.attachments.filter((item) => item.id !== att.id);
      renderAttachments();
      updateSendButton();
    };
    bar.append(chip);
  }
}

function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const s = String(reader.result || "");
      const idx = s.indexOf(",");
      resolve(idx >= 0 ? s.slice(idx + 1) : s);
    };
    reader.onerror = () => reject(new Error(`读取文件「${file.name}」失败`));
    reader.readAsDataURL(file);
  });
}

async function uploadFiles(fileList) {
  const files = [...(fileList || [])].filter(Boolean);
  if (!files.length) return;
  if (state.attachments.length + files.length > 8) {
    showToast("单条消息最多附加 8 个文件");
    return;
  }
  state.uploading = true;
  updateSendButton();
  let added = 0;
  try {
    for (const file of files) {
      if (file.size > 20 * 1024 * 1024) {
        showToast(`「${file.name}」超过 20 MB，已跳过`);
        continue;
      }
      const b64 = await readFileAsBase64(file);
      const resp = await api("/api/uploads", {
        method: "POST",
        body: JSON.stringify({
          filename: file.name || "clipboard.png",
          mime_type: file.type || "",
          data_base64: b64,
        }),
      });
      if (resp.attachment) {
        state.attachments.push(resp.attachment);
        added++;
      }
    }
    renderAttachments();
    if (added) showToast(`已添加 ${added} 个附件`);
  } catch (err) {
    showToast(err.message);
  } finally {
    state.uploading = false;
    updateSendButton();
  }
}

function showAgentContextMenu(x, y, ag) {
  hideSessionContextMenu();
  const menu = $("agentContextMenu");
  if (!menu) return;
  state.ctxAgentId = ag.id;
  menu.classList.remove("hidden");
  const mw = menu.offsetWidth || 176;
  const mh = menu.offsetHeight || 112;
  const left = Math.min(x, window.innerWidth - mw - 10);
  const top = Math.min(y, window.innerHeight - mh - 10);
  menu.style.left = `${Math.max(8, left)}px`;
  menu.style.top = `${Math.max(8, top)}px`;
}

function hideAgentContextMenu() {
  $("agentContextMenu")?.classList.add("hidden");
}

function showSessionContextMenu(x, y, sessionItem) {
  hideAgentContextMenu();
  const menu = $("sessionContextMenu");
  if (!menu) return;
  state.ctxSessionId = sessionItem.id;
  $("sctxPinLabel").textContent = sessionItem.pinned ? "取消置顶" : "置顶";
  $("sctxUnreadLabel").textContent = sessionItem.unread ? "标为已读" : "标为未读";
  $("sctxStopBtn").disabled = !sessionItem.running;
  menu.classList.remove("hidden");
  const mw = menu.offsetWidth || 212;
  const mh = menu.offsetHeight || 240;
  const left = Math.min(x, window.innerWidth - mw - 10);
  const top = Math.min(y, window.innerHeight - mh - 10);
  menu.style.left = `${Math.max(8, left)}px`;
  menu.style.top = `${Math.max(8, top)}px`;
}

function hideSessionContextMenu() {
  $("sessionContextMenu")?.classList.add("hidden");
}

function startInlineSessionRename(sid) {
  const s = state.sessions.find((item) => item.id === sid);
  const row = document.querySelector(`.session-item[data-session-id="${CSS.escape(sid)}"]`);
  if (!s || !row) return;
  state.renamingSessionId = sid;
  const input = document.createElement("input");
  input.type = "text";
  input.className = "session-rename-input";
  input.value = s.title;
  input.maxLength = 80;
  row.innerHTML = "";
  row.appendChild(input);
  input.focus();
  input.select();

  let finished = false;
  const commit = async (save) => {
    if (finished) return;
    finished = true;
    state.renamingSessionId = "";
    const nextTitle = input.value.trim();
    if (save && nextTitle && nextTitle !== s.title) {
      try {
        await post("rename", { title: nextTitle }, sid);
        if (state.currentSessionId === sid && state.session) {
          state.session.title = nextTitle;
          $("roomTitleInput").value = nextTitle;
        }
        await refreshSessions();
        showToast("已重命名群聊");
        return;
      } catch (err) {
        showToast(err.message);
      }
    }
    renderSessions();
  };

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      commit(true);
    } else if (e.key === "Escape") {
      e.preventDefault();
      commit(false);
    }
  });
  input.addEventListener("blur", () => commit(true));
}

async function toggleSessionPin(sid) {
  const s = state.sessions.find((item) => item.id === sid);
  if (!s) return;
  const nextPinned = !s.pinned;
  await post("pin", { pinned: nextPinned }, sid);
  await refreshSessions();
  showToast(nextPinned ? "已置顶该群聊" : "已取消置顶");
}

async function toggleSessionUnread(sid) {
  const s = state.sessions.find((item) => item.id === sid);
  if (!s) return;
  const nextUnread = !s.unread;
  await post("unread", { unread: nextUnread }, sid);
  if (state.currentSessionId === sid && state.session) {
    state.session.unread = nextUnread;
  }
  await refreshSessions();
  showToast(nextUnread ? "已标为未读" : "已标为已读");
}

async function copySessionMarkdownById(sid) {
  const data = await api(`/api/sessions/${sid}/export`);
  await copyText(data.markdown || "", "已复制该群聊完整纪要");
}

async function forkSessionById(sid) {
  const data = await post("fork", {}, sid);
  const created = data?.session;
  await refreshSessions();
  if (created?.id) {
    await loadSession(created.id);
    showToast(`已分支出新会话「${created.title}」`);
  }
}

function syncEditAgentPreview() {
  const name = $("editAgentName").value.trim() || "Agent";
  const vendor = $("editAgentVendor").value.trim() || "";
  const avatar = ($("editAgentAvatar").value.trim() || name.slice(0, 2)).slice(0, 2);
  const color = $("editAgentColor").value || "#424245";
  $("editPreviewAvatar").textContent = avatar;
  $("editPreviewAvatar").style.background = color;
  $("editPreviewName").textContent = name;
  $("editPreviewVendor").textContent = vendor;
  document.querySelectorAll("#editColorSwatches .color-swatch").forEach((sw) => {
    sw.classList.toggle("active", sw.dataset.color.toLowerCase() === color.toLowerCase());
  });
}

function openEditAgentModal(ag) {
  if (!ag) return;
  state.editingAgentId = ag.id;
  const vendorShort = (ag.vendor || "").replace(/\s*\(via agy\)/i, "");
  $("editAgentName").value = ag.name || "";
  $("editAgentVendor").value = vendorShort;
  $("editAgentAvatar").value = ag.avatar || "";
  $("editAgentColor").value = agentColor(ag.id, ag.color);
  const isCustom = Boolean(ag.is_custom);
  $("editCustomOnlyFields").classList.toggle("hidden", !isCustom);
  if (isCustom) {
    $("editAgentExe").value = ag.executable || "";
    $("editAgentArgs").value = ag.extra_args || "";
  }
  syncEditAgentPreview();
  $("editAgentModal").classList.remove("hidden");
  $("editAgentName").focus();
}

async function saveEditAgentStyle() {
  const aid = state.editingAgentId;
  if (!aid) return;
  const btn = $("btnSaveAgentStyle");
  btn.disabled = true;
  try {
    const payload = {
      name: $("editAgentName").value.trim(),
      vendor: $("editAgentVendor").value.trim(),
      avatar: $("editAgentAvatar").value.trim(),
      color: $("editAgentColor").value,
    };
    if (!$("editCustomOnlyFields").classList.contains("hidden")) {
      payload.executable = $("editAgentExe").value.trim();
      payload.extra_args = $("editAgentArgs").value.trim();
    }
    const resp = await api(`/api/agents/${aid}/appearance`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    state.cli = resp.cli || state.cli;
    state.models = resp.models || state.models;
    if (state.session) {
      for (const ag of state.session.agents) {
        if (ag.id === aid) Object.assign(ag, resp.agent);
      }
      renderRoster();
    }
    $("editAgentModal").classList.add("hidden");
    showToast(`已更新「${resp.agent.name}」的外观`);
  } finally {
    btn.disabled = false;
  }
}

async function deleteAgentById(ag) {
  if (!ag) return;
  const hint = ag.is_custom
    ? `确定删除自定义 Agent「${ag.name}」吗？`
    : `确定从列表中删除「${ag.name}」吗？（之后可在「高级设置 → 恢复默认设置」中找回）`;
  if (!confirm(hint)) return;
  const resp = await api(`/api/agents/${ag.id}`, { method: "DELETE" });
  state.cli = resp.cli || state.cli;
  state.models = resp.models || state.models;
  if (state.session) {
    state.session.agents = state.session.agents.filter((item) => item.id !== ag.id);
    renderRoster();
  }
  showToast(`已删除 ${ag.name}`);
}

async function submitImportAgent() {
  const btn = $("btnConfirmImport");
  btn.disabled = true;
  try {
    const resp = await api("/api/agents/import", {
      method: "POST",
      body: JSON.stringify({
        name: $("impName").value.trim(),
        cli: $("impCli").value,
        vendor: $("impVendor").value.trim(),
        avatar: $("impAvatar").value.trim(),
        color: $("impColor").value,
        executable: $("impExecutable").value.trim(),
        model: $("impModel").value.trim(),
        extra_args: $("impExtraArgs").value.trim(),
      }),
    });
    state.cli = resp.cli || state.cli;
    state.models = resp.models || state.models;
    state.quotas = resp.quotas || state.quotas;
    if (state.session && !state.session.agents.some((a) => a.id === resp.agent.id)) {
      state.session.agents.push(resp.agent);
    }
    renderRoster();
    $("importModal").classList.add("hidden");
    showToast(`已导入 ${resp.agent.name}`);
  } finally {
    btn.disabled = false;
  }
}

function renderSummaryControls() {
  const select = $("synthesizerSelect");
  const previous = select.value || "summarizer";
  select.replaceChildren();
  for (const ag of state.session.agents) {
    if (ag.enabled) select.add(new Option(ag.name, ag.id));
  }
  if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  renderRunState();
}

function renderSummaryPreview() {
  const summary = state.session?.summary?.trim();
  $("summaryPreview").innerHTML = summary ? renderMarkdown(summary) :
    '<div class="muted-placeholder">有了有效发言后，可以生成讨论总结。</div>';
  $("synthMeta").textContent = summary
    ? (state.session.summary_stale ? "总结后有新发言 · " : "") + "更新于 " + state.session.summary_updated_at
    : "";
}

async function refreshExport() {
  const sid = state.currentSessionId;
  const data = await api("/api/sessions/" + sid + "/export");
  if (state.currentSessionId === sid) $("markdownRaw").value = data.markdown;
  return data;
}

function switchExportTab(tab) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    const active = b.dataset.tab === tab;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", String(active));
  });
  $("panelSummary").classList.toggle("hidden", tab !== "summary");
  $("panelMarkdown").classList.toggle("hidden", tab !== "markdown");
}

async function openExportModal(tab, summarize = false) {
  if (!state.session) return;
  $("exportModal").classList.remove("hidden");
  switchExportTab(tab);
  renderSummaryPreview();
  if (tab === "markdown") await refreshExport();
  if (summarize && !state.session.summary?.trim() && !$("btnRunSynthesize").disabled) {
    await runAction("synthesize", { synthesizer_id: $("synthesizerSelect").value });
  }
}

async function downloadExport() {
  const response = await fetch("/api/sessions/" + state.currentSessionId + "/export?download=1");
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.error || "下载失败");
  }
  const encoded = response.headers.get("Content-Disposition")?.split("UTF-8''")[1];
  const filename = encoded ? decodeURIComponent(encoded) : "discussion.md";
  if (window.pywebview?.api?.save_markdown) {
    const text = await response.text();
    const res = await window.pywebview.api.save_markdown(filename, text);
    if (res?.saved) showToast("已保存到指定位置并保留本地备份");
    return;
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  showToast("已下载并保存本地备份");
}

const systemColorScheme = window.matchMedia("(prefers-color-scheme: dark)");

function currentThemePref() {
  const pref = document.documentElement.dataset.themePref;
  return (pref === "light" || pref === "dark" || pref === "system") ? pref : "system";
}

function resolveEffectiveTheme(pref) {
  if (pref === "light" || pref === "dark") return pref;
  return systemColorScheme.matches ? "dark" : "light";
}

function currentTheme() {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function syncDesktopTheme(pref, effective) {
  try {
    window.pywebview?.api?.set_theme?.(pref, effective);
  } catch {}
}

function applyTheme(pref, persist = true, animate = false) {
  const normalized = (pref === "light" || pref === "dark" || pref === "system") ? pref : "system";
  const effective = resolveEffectiveTheme(normalized);
  const root = document.documentElement;
  if (animate && root.dataset.theme !== effective) {
    root.classList.add("theme-transitioning");
    clearTimeout(applyTheme._t);
    applyTheme._t = setTimeout(() => root.classList.remove("theme-transitioning"), 250);
  }
  root.dataset.themePref = normalized;
  root.dataset.theme = effective;
  root.style.colorScheme = effective;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", effective === "dark" ? "#1c1c1e" : "#ffffff");

  const labelMap = { system: "外观：跟随系统", light: "外观：浅色模式", dark: "外观：深色模式" };
  const btn = $("btnThemeToggle");
  if (btn) {
    btn.title = `${labelMap[normalized]}（悬停或点击切换）`;
    btn.setAttribute("aria-label", labelMap[normalized]);
  }
  document.querySelectorAll("#themePopover .theme-pill-btn").forEach((pill) => {
    const active = pill.dataset.themeOption === normalized;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-checked", String(active));
  });

  if (persist) {
    try { localStorage.setItem("agent-group-chat:theme", normalized); } catch {}
  }
  syncDesktopTheme(normalized, effective);
}

let themePopoverHideTimer = null;

function openThemePopover() {
  clearTimeout(themePopoverHideTimer);
  const pop = $("themePopover");
  if (!pop) return;
  pop.classList.remove("hidden");
  $("btnThemeToggle")?.setAttribute("aria-expanded", "true");
}

function closeThemePopover(immediate = false) {
  clearTimeout(themePopoverHideTimer);
  const doHide = () => {
    $("themePopover")?.classList.add("hidden");
    $("btnThemeToggle")?.setAttribute("aria-expanded", "false");
  };
  if (immediate) doHide();
  else themePopoverHideTimer = setTimeout(doHide, 180);
}

function updateDesktopMaximizedUI(maximized) {
  const isMax = Boolean(maximized);
  document.documentElement.classList.toggle("is-maximized", isMax);
  const btn = $("btnWinMax");
  if (btn) {
    const label = isMax ? "还原窗口" : "最大化";
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
}

window.__onDesktopWindowState = (maximized) => updateDesktopMaximizedUI(maximized);

function initDesktopWindowChrome() {
  const markDesktop = () => {
    document.documentElement.classList.add("is-desktop");
    window.pywebview?.api?.get_window_state?.().then((res) => {
      if (res && typeof res.maximized === "boolean") updateDesktopMaximizedUI(res.maximized);
    }).catch(() => {});
  };
  if (window.pywebview || window.location.search.includes("desktop=1")) markDesktop();
  window.addEventListener("pywebviewready", markDesktop);

  $("btnWinMin")?.addEventListener("click", (e) => {
    e.currentTarget.blur();
    window.pywebview?.api?.minimize_window?.();
  });
  $("btnWinMax")?.addEventListener("click", async (e) => {
    e.currentTarget.blur();
    const res = await window.pywebview?.api?.toggle_maximize?.();
    if (res && typeof res.maximized === "boolean") updateDesktopMaximizedUI(res.maximized);
  });
  $("btnWinClose")?.addEventListener("click", (e) => {
    e.currentTarget.blur();
    window.pywebview?.api?.close_window?.();
  });

  const titlebar = $("desktopTitlebar");
  if (titlebar) {
    titlebar.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || !window.pywebview?.api?.start_drag) return;
      if (e.target.closest(".win-controls, button, input, select, a")) return;
      if (e.detail >= 2) return;
      e.preventDefault();
      window.pywebview.api.start_drag();
    });
    titlebar.addEventListener("dblclick", async (e) => {
      if (!window.pywebview?.api?.toggle_maximize) return;
      if (e.target.closest(".win-controls, button, input, select, a")) return;
      const res = await window.pywebview.api.toggle_maximize();
      if (res && typeof res.maximized === "boolean") updateDesktopMaximizedUI(res.maximized);
    });
  }

  $("winResizeHandles")?.addEventListener("mousedown", (e) => {
    if (e.button !== 0 || !window.pywebview?.api?.start_resize) return;
    const edge = e.target.closest(".win-resize-edge")?.dataset?.edge;
    if (!edge) return;
    e.preventDefault();
    window.pywebview.api.start_resize(edge);
  });
}

function initTheme() {
  applyTheme(currentThemePref(), false, false);
  systemColorScheme.addEventListener("change", () => {
    if (currentThemePref() === "system") applyTheme("system", false, true);
  });
  window.addEventListener("pywebviewready", () => syncDesktopTheme(currentThemePref(), currentTheme()));
}

function applyEvent(event, data) {
  if (data.session_id !== state.currentSessionId || !state.session || data.seq <= state.eventSeq) return;
  state.eventSeq = data.seq;
  if (event === "status") {
    const wasRunning = Boolean(state.runState.running);
    state.runState = data;
    renderRunState();
    refreshPlan(true);
    if (wasRunning && !data.running) {
      refreshQuotas(true).catch(() => {});
    }
    return;
  }
  if (event === "agents_changed") {
    state.session.agents = data.agents;
    renderRoster();
    return;
  }
  if (event === "title_updated") {
    if (data.title) {
      state.session.title = data.title;
      const input = $("roomTitleInput");
      if (document.activeElement !== input) input.value = data.title;
    }
    return;
  }
  if (event === "turn_delta") {
    const msg = state.streams.get(data.message_id);
    if (msg) {
      msg.content += data.delta;
      msg.reported_model = data.reported_model || msg.reported_model;
      if (data.total_tokens !== undefined && data.total_tokens !== null) {
        msg.total_tokens = data.total_tokens;
      }
      if (data.context_window !== undefined && data.context_window !== null) {
        msg.context_window = data.context_window;
      }
      if (data.context_percent !== undefined && data.context_percent !== null) {
        msg.context_percent = data.context_percent;
      }
      state.pendingPaint.add(msg.id);
      if (!state.paintFrame) state.paintFrame = requestAnimationFrame(flushDeltas);
    }
    return;
  }
  const msg = data.message;
  if (event === "turn_start") {
    state.streams.set(msg.id, msg);
  } else {
    state.streams.delete(msg.id);
    const index = state.session.messages.findIndex((m) => m.id === msg.id);
    if (index === -1) state.session.messages.push(msg);
    else state.session.messages[index] = msg;
  }
  syncStreamDurationTimer();
  showMessage(msg);
  if (data.title) state.session.title = data.title;
  if ("summary" in data) {
    state.session.summary = data.summary;
    state.session.summary_updated_at = data.summary_updated_at;
  }
  if ("summary_stale" in data) state.session.summary_stale = data.summary_stale;
  renderHeader();
  renderRunState();
  if ("summary_stale" in data) renderSummaryPreview();
  if (!$("exportModal").classList.contains("hidden") && !$("panelMarkdown").classList.contains("hidden") && !msg.streaming) {
    handle(refreshExport)();
  }
}

function connectSSE() {
  const source = new EventSource("/api/events");
  source.addEventListener("open", handle(async () => {
    $("connectionStatus").classList.add("hidden");
    const id = state.currentSessionId;
    await refreshSessions(true);
    if (id && id === state.currentSessionId && !state.loading) await loadSession(id);
  }));
  source.addEventListener("error", () => $("connectionStatus").classList.remove("hidden"));
  source.addEventListener("sessions_changed", (e) => {
    state.sessions = JSON.parse(e.data).sessions;
    renderSessions();
    if (state.currentSessionId && !state.sessions.some((s) => s.id === state.currentSessionId) && !state.loading) {
      const next = state.sessions[0];
      if (next) handle(() => loadSession(next.id))();
    }
  });
  for (const event of ["status", "agents_changed", "title_updated", "message", "turn_start", "turn_delta", "turn_done"]) {
    source.addEventListener(event, (e) => {
      const data = JSON.parse(e.data);
      if (state.loading?.id === data.session_id) state.loading.events.push([event, data]);
      else applyEvent(event, data);
    });
  }
}

function autoResizeTextarea() {
  // Keep fixed comfortable multi-line composer height (scrolls internally when content overflows).
}

function setSidebar(open) {
  $("app").classList.toggle("sidebar-open", open);
  $("btnToggleSidebar").setAttribute("aria-expanded", String(open));
}

function bindEvents() {
  $("btnNewChat").onclick = handle(async () => {
    const { session } = await api("/api/sessions", { method: "POST", body: "{}" });
    await refreshSessions();
    await loadSession(session.id);
    $("messageInput").focus();
  });
  $("btnToggleSidebar").onclick = () => setSidebar(!$("app").classList.contains("sidebar-open"));
  $("sidebarScrim").onclick = () => setSidebar(false);
  $("btnRescan").onclick = handle(async () => {
    await refreshStatus(true);
    showToast("扫描完成");
  });
  $("modeSelect").onchange = syncModeUI;
  $("roundsSelect").onchange = () => {
    const val = $("roundsSelect").value;
    if (val === "custom") {
      openCustomRoundsModal();
      return;
    }
    state.roundsValue = Math.max(1, Math.min(20, Number(val) || 1));
    refreshPlan();
  };
  $("btnCloseCustomRounds").onclick = () => closeCustomRoundsModal(true);
  $("btnCancelCustomRounds").onclick = () => closeCustomRoundsModal(true);
  $("btnApplyCustomRounds").onclick = submitCustomRounds;
  $("customRoundsInput").onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      submitCustomRounds();
    }
  };
  $("roundPresets").onclick = (e) => {
    const btn = e.target.closest(".round-preset-btn");
    if (!btn) return;
    $("customRoundsInput").value = btn.dataset.round;
    submitCustomRounds();
  };
  $("customRoundsModal").onclick = (e) => {
    if (e.target === $("customRoundsModal")) closeCustomRoundsModal(true);
  };
  $("roomTitleInput").onblur = handle(async (e) => {
    const title = e.target.value.trim();
    if (!state.session) return;
    if (!title) e.target.value = state.session.title;
    else if (title !== state.session.title) {
      const sid = state.currentSessionId;
      await post("rename", { title }, sid);
      if (state.currentSessionId === sid) state.session.title = title;
    }
  });
  $("roomTitleInput").onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing) e.target.blur();
  };
  $("btnSend").onclick = sendMessage;
  $("btnContinue").onclick = handle(() => runAction("continue", { mode: $("modeSelect").value, rounds: 1 }));
  $("btnStop").onclick = handle(async () => {
    $("btnStop").disabled = true;
    try { await post("stop"); } finally { renderRunState(); }
  });
  $("messageInput").oninput = () => {
    autoResizeTextarea();
    refreshPlan();
  };
  $("messageInput").onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendMessage();
    }
  };
  $("starterChips").onclick = (e) => {
    const chip = e.target.closest(".starter-chip");
    if (!chip) return;
    const input = $("messageInput");
    input.value = chip.dataset.prompt || "";
    input.focus();
    autoResizeTextarea();
    refreshPlan();
  };
  compactView.addEventListener("change", () => {
    for (const details of $("messagesContainer").querySelectorAll(".compared details")) {
      details.open = !compactView.matches;
    }
  });
  $("messagesContainer").onclick = handle(async (e) => {
    const button = e.target.closest("[data-msg-action]");
    if (!button) return;
    const msg = findMessage(button.closest(".msg-row").dataset.id);
    if (!msg) return;
    switch (button.dataset.msgAction) {
      case "copy": return copyText(msg.content, "已复制发言");
      case "jump": return jumpToMessage(msg.reply_to);
      case "retry": return runAction("retry", { message_id: msg.id });
      case "reply":
        state.replyTo = msg.id;
        renderReply();
        refreshPlan();
        $("messageInput").focus();
    }
  });
  $("replyJump").onclick = () => jumpToMessage(state.replyTo);
  $("btnClearReply").onclick = () => {
    state.replyTo = "";
    renderReply();
    refreshPlan();
  };
  $("btnAttach").onclick = () => $("fileInput").click();
  $("fileInput").onchange = (e) => {
    uploadFiles(e.target.files);
    e.target.value = "";
  };
  $("messageInput").addEventListener("paste", (e) => {
    const items = [...(e.clipboardData?.items || [])];
    const files = items.filter((it) => it.kind === "file").map((it) => it.getAsFile()).filter(Boolean);
    if (files.length) {
      e.preventDefault();
      uploadFiles(files);
    }
  });
  const composerBox = $("composerBox");
  composerBox.addEventListener("dragover", (e) => {
    e.preventDefault();
    composerBox.classList.add("dragover");
  });
  composerBox.addEventListener("dragleave", (e) => {
    if (!composerBox.contains(e.relatedTarget)) composerBox.classList.remove("dragover");
  });
  composerBox.addEventListener("drop", (e) => {
    e.preventDefault();
    composerBox.classList.remove("dragover");
    if (e.dataTransfer?.files?.length) uploadFiles(e.dataTransfer.files);
  });

  $("sessionContextMenu").addEventListener("click", handle(async (e) => {
    const item = e.target.closest("[data-sctx]");
    if (!item || item.disabled) return;
    const sid = state.ctxSessionId;
    const target = state.sessions.find((s) => s.id === sid);
    hideSessionContextMenu();
    if (!target) return;
    switch (item.dataset.sctx) {
      case "rename":
        startInlineSessionRename(sid);
        break;
      case "pin":
        await toggleSessionPin(sid);
        break;
      case "unread":
        await toggleSessionUnread(sid);
        break;
      case "copy":
        await copySessionMarkdownById(sid);
        break;
      case "fork":
        await forkSessionById(sid);
        break;
      case "stop":
        await post("stop", {}, sid);
        showToast("已发送停止指令");
        break;
      case "delete":
        if (!confirm(`确定删除群聊「${target.title}」吗？`)) return;
        await api(`/api/sessions/${sid}`, { method: "DELETE" });
        await refreshSessions(true);
        break;
    }
  }));
  $("agentContextMenu").addEventListener("click", handle(async (e) => {
    const item = e.target.closest("[data-ctx]");
    if (!item) return;
    const ag = state.session?.agents.find((a) => a.id === state.ctxAgentId);
    hideAgentContextMenu();
    if (!ag) return;
    if (item.dataset.ctx === "edit") openEditAgentModal(ag);
    else if (item.dataset.ctx === "test") {
      showToast(`正在测试 ${ag.name} 连接…`);
      await runCliTest(ag, document.createElement("button"));
    } else if (item.dataset.ctx === "delete") {
      await deleteAgentById(ag);
    }
  }));
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#agentContextMenu")) hideAgentContextMenu();
    if (!e.target.closest("#sessionContextMenu")) hideSessionContextMenu();
    if (!e.target.closest("#themeSwitcherWrap")) closeThemePopover(true);
  });
  window.addEventListener("blur", () => {
    hideAgentContextMenu();
    hideSessionContextMenu();
  });
  $("sessionList").addEventListener("scroll", hideSessionContextMenu);
  $("agentRoster").addEventListener("scroll", () => {
    hideAgentContextMenu();
    hideQuotaPopover();
  });
  ["editAgentName", "editAgentVendor", "editAgentAvatar", "editAgentColor"].forEach((id) => {
    $(id).oninput = syncEditAgentPreview;
  });
  $("editColorSwatches").onclick = (e) => {
    const sw = e.target.closest(".color-swatch");
    if (!sw) return;
    $("editAgentColor").value = sw.dataset.color;
    syncEditAgentPreview();
  };
  $("btnSaveAgentStyle").onclick = handle(saveEditAgentStyle);

  $("btnImportAgent").onclick = openImportModal;
  $("impCli").onchange = syncImportPreset;
  $("impVendor").oninput = () => { $("impVendor").dataset.edited = "1"; };
  $("impAvatar").oninput = () => { $("impAvatar").dataset.edited = "1"; };
  $("btnBrowseExe").onclick = handle(async () => {
    const res = await window.pywebview?.api?.pick_executable?.();
    if (res?.picked && res.path) $("impExecutable").value = res.path;
  });
  $("btnConfirmImport").onclick = handle(submitImportAgent);
  $("btnOpenRoles").onclick = openRolesModal;
  $("btnSaveRoles").onclick = handle(async () => {
    const updated = [...$("roleEditors").querySelectorAll(".role-card")].map((card) => ({
      id: card.dataset.id, role: card.querySelector(".role-input").value.trim(),
      system_prompt: card.querySelector(".prompt-input").value.trim(),
    }));
    await saveAgents(updated);
    $("rolesModal").classList.add("hidden");
  });
  $("btnResetRoles").onclick = handle(async () => {
    await saveAgents(null);
    openRolesModal();
    showToast("已恢复默认设置");
  });
  $("btnSearchHistory").onclick = openSearchModal;
  $("searchInput").oninput = () => runHistorySearch(false);
  $("searchInput").onkeydown = (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      updateSearchSelection(searchState.selectedIdx + 1);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      updateSearchSelection(searchState.selectedIdx - 1);
    } else if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      const items = [...$("searchResultsBody").querySelectorAll("[data-search-nav]")];
      const chosen = items[searchState.selectedIdx];
      if (chosen) {
        handle(() => jumpToSearchResult(chosen.dataset.sid, chosen.dataset.mid, searchState.data?.terms || []))();
      }
    }
  };
  $("btnClearSearch").onclick = () => {
    $("searchInput").value = "";
    $("searchInput").focus();
    runHistorySearch(true);
  };
  $("searchFilterGroup").onclick = (e) => {
    const btn = e.target.closest(".search-filter-btn");
    if (!btn) return;
    searchState.scope = btn.dataset.searchScope || "all";
    runHistorySearch(true);
  };
  $("searchResultsBody").onclick = handle(async (e) => {
    const copyBtn = e.target.closest("[data-copy-code]");
    if (copyBtn) {
      e.stopPropagation();
      const code = searchState.codeMap.get(copyBtn.dataset.copyCode) || "";
      if (code) await copyText(code, "已复制代码片段");
      return;
    }
    const nav = e.target.closest("[data-search-nav]");
    if (!nav) return;
    await jumpToSearchResult(nav.dataset.sid, nav.dataset.mid, searchState.data?.terms || []);
  });

  $("btnSynthesize").onclick = handle(() => openExportModal("summary", true));
  $("badgeHasSummary").onclick = handle(() => openExportModal("summary"));
  $("btnExport").onclick = handle(() => openExportModal("markdown"));
  const themeWrap = $("themeSwitcherWrap");
  themeWrap.addEventListener("mouseenter", openThemePopover);
  themeWrap.addEventListener("mouseleave", () => closeThemePopover(false));
  $("btnThemeToggle").onclick = (e) => {
    e.stopPropagation();
    const pop = $("themePopover");
    if (pop.classList.contains("hidden")) openThemePopover();
    else closeThemePopover(true);
  };
  $("themePopover").onclick = (e) => {
    const pill = e.target.closest(".theme-pill-btn");
    if (!pill) return;
    applyTheme(pill.dataset.themeOption, true, true);
  };
  $("btnRunSynthesize").onclick = handle(() => runAction("synthesize", { synthesizer_id: $("synthesizerSelect").value }));
  $("synthesizerSelect").onchange = renderRunState;
  document.querySelectorAll(".tab-btn").forEach((button) => {
    button.onclick = handle(async () => {
      switchExportTab(button.dataset.tab);
      if (button.dataset.tab === "markdown") await refreshExport();
    });
  });
  $("btnCopySummary").onclick = () => {
    const summary = state.session?.summary?.trim();
    if (summary) copyText(summary, "已复制讨论总结");
    else showToast("当前没有总结");
  };
  $("btnCopyAll").onclick = handle(async () => copyText((await refreshExport()).markdown, "已复制完整纪要"));
  $("btnDownloadMd").onclick = handle(downloadExport);
  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.onclick = () => $(btn.dataset.close).classList.add("hidden");
  });
  document.querySelectorAll(".modal-backdrop").forEach((bg) => {
    if (bg.id === "customRoundsModal") return;
    bg.onclick = (e) => { if (e.target === bg) bg.classList.add("hidden"); };
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if ($("searchModal").classList.contains("hidden")) openSearchModal();
      else closeSearchModal();
      return;
    }
    if (e.altKey && e.shiftKey && e.key.toLowerCase() === "p" && state.currentSessionId) {
      e.preventDefault();
      handle(() => toggleSessionPin(state.currentSessionId))();
      return;
    }
    if (e.key === "Escape") {
      hideAgentContextMenu();
      hideSessionContextMenu();
      hideQuotaPopover();
      closeThemePopover(true);
      closeCustomRoundsModal(true);
      closeSearchModal();
      document.querySelectorAll(".modal-backdrop").forEach((modal) => modal.classList.add("hidden"));
    }
  });
}

function initFocusRingGuard() {
  let suppressAutoFocusUntil = Date.now() + 800;
  let lastPointerDown = 0;

  const clearNonInputFocus = () => {
    document.documentElement.classList.remove("keyboard-nav");
    const active = document.activeElement;
    if (active && /^(BUTTON|SELECT|SUMMARY|A)$/.test(active.tagName)) {
      active.blur();
    }
  };

  document.addEventListener("keydown", (e) => {
    if (e.key === "Tab") {
      suppressAutoFocusUntil = 0;
      document.documentElement.classList.add("keyboard-nav");
    }
  }, true);

  document.addEventListener("pointerdown", () => {
    lastPointerDown = Date.now();
    document.documentElement.classList.remove("keyboard-nav");
  }, true);

  document.addEventListener("focusin", (e) => {
    const target = e.target;
    if (!target || !/^(BUTTON|SELECT|SUMMARY|A)$/.test(target.tagName)) return;
    const isKeyboard = document.documentElement.classList.contains("keyboard-nav");
    const isRecentPointer = (Date.now() - lastPointerDown) < 250;
    if (!isKeyboard && !isRecentPointer && Date.now() <= suppressAutoFocusUntil) {
      target.blur();
    }
  }, true);

  window.addEventListener("focus", () => {
    suppressAutoFocusUntil = Date.now() + 300;
    clearNonInputFocus();
  });
  window.addEventListener("blur", () => document.documentElement.classList.remove("keyboard-nav"));
  window.addEventListener("pywebviewready", () => {
    suppressAutoFocusUntil = Date.now() + 500;
    clearNonInputFocus();
  });
  clearNonInputFocus();
  requestAnimationFrame(clearNonInputFocus);
}

initTheme();
initFocusRingGuard();
initDesktopWindowChrome();
renderStarterChips();
bindEvents();
syncModeUI();
connectSSE();
handle(() => refreshSessions(true))();
handle(() => refreshStatus())();
