#!/usr/bin/env python3
"""估值计算：读取公司财务数据 JSON，计算 PE/PB/PEG/股息率/EV÷FCF，并做两阶段 DCF、
敏感性分析和反向 DCF（当前股价隐含的增速）。

用法：
    python valuate.py company.json [--g1 .15] [--g2 .08] [--g3 .025] [--r .09]
                                   [--g 增速] [--f0 基期自由现金流]

自由现金流取最近一年「经营现金流 − 资本开支」；未提供时用扣非净利润近似并提示。
"""
import argparse
import json
import statistics
import sys

FINANCIAL_INDUSTRIES = {"银行", "保险", "券商", "金融"}


def p(x, digits=1):
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def load(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not data.get("name"):
        sys.exit("缺少字段：name")
    if not data.get("name"):
        sys.exit("缺少字段：name")
    for k in ("price", "shares"):
        if not isinstance(data.get(k), (int, float)):
            sys.exit(f"缺少字段或不是数字：{k}")
    if data["shares"] <= 0:
        sys.exit("shares 必须大于 0")
    for k in ("net_profit", "equity"):
        if latest(data, k) is None:
            sys.exit(f"缺少字段或不是数字数组：{k}")
    return data


def latest(data, key):
    v = data.get(key)
    if isinstance(v, list) and v and isinstance(v[-1], (int, float)):
        return v[-1]
    return None


def g_series(v):
    if isinstance(v, list) and len(v) >= 2 and all(isinstance(x, (int, float)) for x in v[-2:]) and v[-2] > 0:
        return v[-1] / v[-2] - 1
    return None


def dcf(f0, g1, g2, g3, r):
    if r <= g3:
        return None
    rows, pv_sum, f = [], 0.0, f0
    for t in range(1, 11):
        f *= 1 + (g1 if t <= 5 else g2)
        pv_sum += f / (1 + r) ** t
        rows.append((t, f, f / (1 + r) ** t))
    tv = f * (1 + g3) / (r - g3)
    pv_tv = tv / (1 + r) ** 10
    return {"rows": rows, "pv_sum": pv_sum, "tv": tv, "pv_tv": pv_tv, "ev": pv_sum + pv_tv}


def implied_growth(value_of, mc):
    lo, hi = -0.5, 1.0
    if value_of(lo) > mc:
        return "低于 -50%"
    if value_of(hi) < mc:
        return "高于 100%"
    for _ in range(60):
        mid = (lo + hi) / 2
        if value_of(mid) < mc:
            lo = mid
        else:
            hi = mid
    return f"{(lo + hi) / 2 * 100:.1f}%"


def compare(x, base, unit):
    rel = x / base - 1
    word = "偏低" if rel < -0.3 else "接近" if rel < 0.2 else "偏高"
    return f"{base:g} {unit}（{rel * 100:+.0f}%）", word


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="估值计算")
    ap.add_argument("json_file")
    ap.add_argument("--g1", type=float, default=0.15, help="未来 1-5 年自由现金流增速，默认 0.15")
    ap.add_argument("--g2", type=float, default=0.08, help="第 6-10 年增速，默认 0.08")
    ap.add_argument("--g3", type=float, default=0.025, help="10 年后永续增速，默认 0.025")
    ap.add_argument("--r", type=float, default=0.09, help="折现率，默认 0.09")
    ap.add_argument("--g", type=float, help="用于 PEG 的预期净利润增速，默认取 --g1")
    ap.add_argument("--f0", type=float, help="基期自由现金流，默认取最近一年经营现金流−资本开支")
    a = ap.parse_args()
    data = load(a.json_file)

    price, shares = data["price"], data["shares"]
    mc = price * shares
    adj = latest(data, "adjusted_net_profit")
    profit = adj if adj is not None else latest(data, "net_profit")
    profit_label = "扣非净利润" if adj is not None else "净利润"
    equity = latest(data, "equity")
    peers = [x for x in data.get("sector_peers", []) if isinstance(x, dict)]

    def peer_median(key):
        vals = [x[key] for x in peers if isinstance(x.get(key), (int, float)) and x[key] > 0]
        return statistics.median(vals) if vals else None

    peer_pe, peer_pb = peer_median("pe"), peer_median("pb")
    hist_pe = data.get("hist_pe_median")
    if not (isinstance(hist_pe, (int, float)) and hist_pe > 0):
        hist_pe = None
    trailing = g_series(data.get("adjusted_net_profit") or data.get("net_profit"))
    if a.g is not None:
        g, g_src = a.g, "命令行 --g"
    elif trailing is not None:
        g, g_src = trailing, f"过去一年实际增速 {p(trailing)}，用 --g 指定你的预期增速"
    else:
        g, g_src = a.g1, "未取到历史增速，暂用 --g1，用 --g 指定"

    def row(name, value, ref="", judge=""):
        print(f"| {name} | {value} | {ref} | {judge} |")

    print(f"# 估值计算：{data['name']}")
    print(f"\n股价 {price:g} × 股本 {shares:g} = 市值 {mc:,.2f}；盈利口径：最近一年{profit_label} {profit:,.2f}")

    print("\n## 一、相对估值")
    print("| 指标 | 数值 | 参照 | 判断 |")
    print("|---|---|---|---|")
    if profit > 0:
        pe = mc / profit
        refs, notes = [], []
        for base, label in ((peer_pe, "同行中位"), (hist_pe, "自身历史中位")):
            if base:
                text, word = compare(pe, base, "倍")
                refs.append(label + " " + text)
                notes.append(word)
        row("PE", f"{pe:.1f} 倍", "；".join(refs) or "未提供参照", "；".join(notes) or "无参照，无法判断")
        row("盈利收益率（1÷PE）", p(1 / pe), "可与无风险利率比较", "越高越便宜")
        if g > 0:
            row(f"PEG（增速 {p(g, 0)}）", f"{pe / (g * 100):.2f}", "小于 0.8 偏低，约 1 合理，大于 1.5 偏高",
                "偏低" if pe / (g * 100) < 0.8 else "合理" if pe / (g * 100) <= 1.5 else "偏高")
        else:
            row("PEG", "不适用", f"增速 {p(g, 0)}", "没有增长时 PEG 失效")
        print(f"\nPEG 增速口径：{g_src}")
    else:
        row("PE", "不适用", f"{profit_label}为负", "亏损时 PE 失效，改用 PB 或 EV÷营收")
    if equity > 0:
        if peer_pb:
            text, word = compare(mc / equity, peer_pb, "倍")
            row("PB", f"{mc / equity:.2f} 倍", "同行中位 " + text, word)
        else:
            row("PB", f"{mc / equity:.2f} 倍", "未提供同行 PB", "无参照，无法判断")
    else:
        row("PB", "不适用", "净资产不为正", "优先排查持续经营风险")
    divd = latest(data, "dividend")
    if divd is not None:
        row("股息率", p(divd / mc, 2), f"最近一年分红 {divd:,.2f}", "需确认分红由真实利润和现金支撑")

    cash, debt, capex = latest(data, "cash"), latest(data, "interest_debt"), latest(data, "capex")
    ocf = latest(data, "operating_cashflow")
    net_cash = cash - debt if cash is not None and debt is not None else 0.0
    if a.f0 is not None:
        fcf, fcf_src = a.f0, "命令行 --f0"
    elif ocf is not None and capex is not None:
        fcf, fcf_src = ocf - capex, "经营现金流 − 资本开支"
    elif ocf is not None and ocf > 0:
        fcf, fcf_src = ocf, "经营现金流近似（未提供资本开支，未扣除再投入，偏乐观）"
    else:
        fcf, fcf_src = None, None
    if fcf is None and profit > 0:
        fcf, fcf_src = profit, f"以{profit_label}近似（未提供现金流和资本开支，偏乐观）"
    if cash is not None and debt is not None:
        if fcf and fcf > 0:
            row("EV÷FCF", f"{(mc - net_cash) / fcf:.1f} 倍", f"EV = 市值 − 净现金 {net_cash:,.2f}", "小于 15 倍通常不贵")
        else:
            row("EV÷FCF", "不适用", "自由现金流不为正", "亏损或重投入阶段")

    print("\n## 二、绝对估值（DCF）")
    if data.get("industry") in FINANCIAL_INDUSTRIES:
        print(f"{data['industry']}行业：负债和现金流结构特殊，DCF 与 EV 指标不适用，请以 PB÷ROE 为主。")
    elif fcf is None or fcf <= 0:
        print(f"基期自由现金流为 {fcf}，DCF 不适用。")
    else:
        res = dcf(fcf, a.g1, a.g2, a.g3, a.r)
        if not res:
            print("折现率必须大于永续增速，请调整 --r 或 --g3。")
        else:
            value = res["ev"] + net_cash
            per_share = value / shares
            print(f"基期自由现金流 {fcf:,.2f}（来源：{fcf_src}）")
            print(f"假设：前 5 年增速 {p(a.g1, 0)}，第 6-10 年 {p(a.g2, 0)}，永续 {p(a.g3, 1)}，折现率 {p(a.r, 1)}")
            if trailing is not None and trailing < 0 and a.g1 > 0:
                print(f"注意：公司利润过去一年下滑 {p(trailing)}，而假设前 5 年正增长 {p(a.g1, 0)}，两者矛盾。"
                      "请用 --g1 / --g2 传入符合实际的增速后重新计算。")
            print("\n| 年份 | 自由现金流 | 折现到今天 |")
            print("|---|---|---|")
            for t, f, pv in res["rows"]:
                print(f"| 第 {t} 年 | {f:,.2f} | {pv:,.2f} |")
            print(f"| 终值（第 10 年后） | {res['tv']:,.2f} | {res['pv_tv']:,.2f} |")
            margin = per_share / price - 1
            judge = "市值明显低于该假设下的内在价值" if margin > 0.3 else "市值接近内在价值" if margin > -0.1 else "市值高于内在价值（或假设偏保守）"
            print(f"\n股权内在价值 {value:,.2f}，折合每股 {per_share:,.2f}，较股价 {price:g} 元 {margin * 100:+.0f}% → {judge}")
            print(f"终值占内在价值 {p(res['pv_tv'] / res['ev'], 0)}：结果高度依赖永续增速与折现率。")

            print("\n### 敏感性：内在价值相对当前市值的溢价（行：折现率；列：永续增速）")
            gs = [0.01, 0.02, 0.03, 0.04, 0.05]
            print("| 折现率＼永续增速 | " + " | ".join(p(x, 0) for x in gs) + " |")
            print("|---|" + "---|" * len(gs))
            for rr in [a.r + x for x in (-0.02, -0.01, 0, 0.01, 0.02)]:
                cells = []
                for g3 in gs:
                    x = dcf(fcf, a.g1, a.g2, g3, rr)
                    cells.append("不适用" if not x else f"{((x['ev'] + net_cash) / mc - 1) * 100:+.0f}%")
                print(f"| {p(rr, 1)} | " + " | ".join(cells) + " |")

            def equity_value(g1):
                x = dcf(fcf, g1, a.g2, a.g3, a.r)
                return (x["ev"] + net_cash) if x else 1e18

            print("\n### 反向 DCF：当前股价意味着什么？")
            print(f"若第 6-10 年增速 {p(a.g2, 0)}、永续 {p(a.g3, 1)}、折现率 {p(a.r, 1)}，"
                  f"则当前股价隐含未来 5 年自由现金流年增速须达到：{implied_growth(equity_value, mc)}")
            print("拿这个隐含增速和公司过去 3 年的实际增速、行业空间对比，过高则说明价格已透支。")


if __name__ == "__main__":
    main()
