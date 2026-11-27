#!/usr/bin/env python3
"""财务体检：读取公司财务数据 JSON，计算关键指标并标出异常信号。

用法：
    python analyze.py company.json

输入格式见 assets/company_template.json。所有金额单位须一致（如亿元）。
"""
import argparse
import json
import sys

REQUIRED = ["name", "years", "revenue", "net_profit", "total_assets", "total_liabilities", "equity"]
SERIES = REQUIRED[2:]
FINANCIAL_INDUSTRIES = {"银行", "保险", "券商", "金融"}
LABEL = {
    "adjusted_net_profit": "扣非净利润", "gross_profit": "毛利", "operating_cashflow": "经营活动现金流净额",
    "receivables": "应收账款", "inventory": "存货", "goodwill": "商誉", "cash": "货币资金",
    "interest_debt": "有息负债", "current_assets": "流动资产", "current_liabilities": "流动负债",
    "capex": "资本开支", "dividend": "现金分红总额",
}


def load(path):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        sys.exit(f"JSON 解析失败：{e}")
    if not isinstance(data, dict):
        sys.exit("JSON 顶层必须是对象")
    years = data.get("years")
    if not isinstance(years, list) or len(years) < 2:
        sys.exit("years 至少需要 2 年数据")
    n = len(years)

    def ok(v):
        return isinstance(v, list) and len(v) == n and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)

    problems = [f"缺少必填字段：{k}" for k in REQUIRED if not data.get(k)]
    problems += [f"{k} 必须是 {n} 个数字的数组（与 years 等长）"
                 for k in SERIES if data.get(k) is not None and not ok(data[k])]
    if problems:
        sys.exit("输入有误：\n  " + "\n  ".join(problems))
    data["_n"] = n
    return data


def s(data, key):
    v = data.get(key)
    return v if isinstance(v, list) and len(v) == data["_n"] and all(isinstance(x, (int, float)) for x in v) else None


def g(cur, prev):
    if cur is None or prev is None or prev <= 0:
        return None
    return cur / prev - 1


def d(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def p(x, digits=1):
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def num(x):
    return "—" if x is None else f"{x:,.2f}".rstrip("0").rstrip(".")


def trailing_below(seq, threshold):
    k = 0
    for x in reversed(seq):
        if x is None or x >= threshold:
            break
        k += 1
    return k


def analyze(data):
    n, years = data["_n"], data["years"]
    rev, npf, ta, tl, eq = (data[k] for k in ["revenue", "net_profit", "total_assets", "total_liabilities", "equity"])
    adj = s(data, "adjusted_net_profit") or npf
    gp, ocf, ar, inv = (s(data, k) for k in ["gross_profit", "operating_cashflow", "receivables", "inventory"])
    gw, cash, debt = (s(data, k) for k in ["goodwill", "cash", "interest_debt"])
    ca, cl, capex, divd = (s(data, k) for k in ["current_assets", "current_liabilities", "capex", "dividend"])
    profit = adj or npf

    def growth(v):
        return [None] + [g(v[i], v[i - 1]) for i in range(1, n)]

    rg, pg, npg = growth(rev), growth(profit), growth(npf)
    gm = [d(x, y) for x, y in zip(gp, rev)] if gp else None
    nm = [d(x, y) for x, y in zip(npf, rev)]
    roe = [npf[0] / eq[0]] + [npf[i] / ((eq[i] + eq[i - 1]) / 2) for i in range(1, n)]
    dr = [d(x, y) for x, y in zip(tl, ta)]
    ncr = [d(x, y) for x, y in zip(ocf, npf)] if ocf else None
    arg, invg = (growth(ar) if ar else None), (growth(inv) if inv else None)
    cr = [d(x, y) for x, y in zip(ca, cl)] if ca and cl else None
    qr = [d(x - (inv[i] if inv else 0), y) for i, (x, y) in enumerate(zip(ca, cl))] if ca and cl else None
    gwr = [d(x, y) for x, y in zip(gw, eq)] if gw else None
    fcf = [x - y for x, y in zip(ocf, capex)] if ocf and capex else None
    payout = [d(x, y) for x, y in zip(divd, npf)] if divd else None
    netcash = [x - y for x, y in zip(cash, debt)] if cash and debt else None

    rows = [
        ("营业收入", [num(x) for x in rev]), ("营收增速", [p(x) for x in rg]),
        ("毛利率", [p(x) for x in gm] if gm else None),
        ("净利润", [num(x) for x in npf]), ("净利润增速", [p(x) for x in npg]),
        ("扣非净利润", [num(x) for x in adj]), ("扣非净利润增速", [p(x) for x in pg]),
        ("净利率", [p(x) for x in nm]), ("经营现金流净额", [num(x) for x in ocf] if ocf else None),
        ("净现比（现金流÷净利润）", [p(x) for x in ncr] if ncr else None),
        ("ROE", [p(x) for x in roe]), ("资产负债率", [p(x, 0) for x in dr]),
        ("应收账款（增速）", [f"{num(x)}（{p(y)}）" for x, y in zip(ar, arg)] if ar else None),
        ("存货（增速）", [f"{num(x)}（{p(y)}）" for x, y in zip(inv, invg)] if inv else None),
        ("流动比率", [num(x) for x in cr] if cr else None), ("速动比率", [num(x) for x in qr] if qr else None),
        ("商誉÷净资产", [p(x, 0) for x in gwr] if gwr else None),
        ("自由现金流", [num(x) for x in fcf] if fcf else None),
        ("净现金（货币资金−有息负债）", [num(x) for x in netcash] if netcash else None),
        ("分红率", [p(x, 0) for x in payout] if payout else None),
    ]

    F = []
    add = lambda sev, text: F.append((sev, text))  # noqa: E731
    last = n - 1
    if rg[last] is not None:
        k = trailing_below(rg[1:], 0)
        if k >= 2 or rg[last] <= -0.15:
            add("bad", f"营收下滑：最近一年 {p(rg[last])}，已连续 {k} 年负增长")
        elif k == 1:
            add("warn", f"营收下滑：最近一年 {p(rg[last])}")
        elif rg[last] >= 0.15:
            add("good", f"营收增长 {p(rg[last])}")
    else:
        add("warn", "营收增速无法计算（上年营收不为正）")

    if pg[last] is not None:
        k = trailing_below(pg[1:], 0)
        if k >= 2 or pg[last] <= -0.20:
            add("bad", f"扣非净利润下滑：最近一年 {p(pg[last])}，已连续 {k} 年负增长")
        elif k == 1:
            add("warn", f"扣非净利润下滑：最近一年 {p(pg[last])}")
        elif pg[last] >= 0.15:
            add("good", f"扣非净利润增长 {p(pg[last])}")
    if adj is not npf and npf[last] > 0:
        share = (npf[last] - adj[last]) / npf[last]
        if share >= 0.30:
            add("bad", f"非经常性损益占净利润 {p(share, 0)}，估值应使用扣非净利润")
        elif share >= 0.15:
            add("warn", f"非经常性损益占净利润 {p(share, 0)}")

    if gm and all(x is not None for x in gm):
        diff = gm[last] - gm[0]
        if diff <= -0.03:
            add("warn", f"毛利率下降：{p(gm[0])} → {p(gm[last])}")
        elif gm[last] >= 0.30 and abs(diff) < 0.02:
            add("good", f"毛利率 {p(gm[last])} 且保持稳定")

    if roe[last] >= 0.15:
        add("good", f"ROE {p(roe[last])}")
    elif roe[last] < 0.08:
        add("warn", f"ROE 仅 {p(roe[last])}")
    if roe[last] - roe[0] <= -0.05:
        add("warn", f"ROE 滑坡：{p(roe[0])} → {p(roe[last])}")

    if data.get("industry") in FINANCIAL_INDUSTRIES:
        pass
    elif ncr:
        tot_np, tot_ocf = sum(npf), sum(ocf)
        if tot_np > 0 and tot_ocf / tot_np < 0.7:
            add("bad", f"利润含金量低：{n} 年累计净现比仅 {tot_ocf / tot_np:.2f}（利润没有变成现金）")
        elif tot_np > 0 and tot_ocf / tot_np >= 1:
            add("good", f"{n} 年累计净现比 {tot_ocf / tot_np:.2f}，利润质量好")
        else:
            add("warn", f"{n} 年累计净现比 {tot_ocf / tot_np:.2f}" if tot_np > 0 else "净利润为负，净现比不适用")
    else:
        add("warn", "未提供经营现金流，无法判断利润质量")

    for name, series, growths in (("应收账款", ar, arg), ("存货", inv, invg)):
        if growths and growths[last] is not None and rg[last] is not None:
            gap = growths[last] - rg[last]
            if gap >= 0.30:
                add("bad", f"{name}增速 {p(growths[last])}，远超营收增速 {p(rg[last])}")
            elif gap >= 0.15:
                add("warn", f"{name}增速 {p(growths[last])}，明显高于营收增速 {p(rg[last])}")

    is_financial = data.get("industry") in FINANCIAL_INDUSTRIES
    if is_financial:
        add("good", f"{data['industry']}行业：资产负债率与净现比不适用，改看不良率、资本充足率、净息差等专项指标")
    elif dr[last] > 0.70:
        add("bad", f"资产负债率 {p(dr[last], 0)}，偏高")
    elif dr[last] > 0.60:
        add("warn", f"资产负债率 {p(dr[last], 0)}，偏高")
    if gwr and gwr[last] > 0.30:
        add("warn", f"商誉占净资产 {p(gwr[last], 0)}，存在减值风险")
    if cr and cr[last] < 1:
        add("warn", f"流动比率 {num(cr[last])}，短期偿债压力大")
    if fcf and fcf[last] < 0:
        add("bad" if all(x < 0 for x in fcf) else "warn", "自由现金流为负" + ("（连续多年）" if all(x < 0 for x in fcf) else ""))
    if payout and npf[last] > 0 and payout[last] > 1:
        add("warn", f"分红率 {p(payout[last], 0)}，超过当年净利润")
    if netcash and netcash[last] < 0 and d(debt[last], eq[last]) > 1:
        add("warn", f"有息负债超过货币资金，且为净资产的 {p(d(debt[last], eq[last]), 0)}")

    return rows, F


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="财务体检")
    ap.add_argument("json_file", help="公司财务数据 JSON")
    a = ap.parse_args()
    data = load(a.json_file)
    rows, flags = analyze(data)

    print(f"# 财务体检：{data['name']}")
    missing = [v for k, v in LABEL.items() if s(data, k) is None]
    if missing:
        print(f"\n未提供的数据：{'、'.join(missing)}（相关指标已跳过）")
    print("\n| 指标 | " + " | ".join(str(y) for y in data["years"]) + " |")
    print("|---|" + "---|" * len(data["years"]))
    for name, vals in rows:
        if vals:
            print(f"| {name} | " + " | ".join(vals) + " |")

    icon = {"good": "[良好]", "warn": "[警示]", "bad": "[高危]"}
    order = {"bad": 0, "warn": 1, "good": 2}
    counts = {k: sum(1 for sev, _ in flags if sev == k) for k in order}
    print(f"\n## 信号：高危 {counts['bad']} 项，警示 {counts['warn']} 项，良好 {counts['good']} 项")
    for sev, text in sorted(flags, key=lambda x: order[x[0]]):
        print(f"- {icon[sev]} {text}")

    if counts["bad"]:
        verdict = "存在高危信号：先查清原因，再谈估值。"
    elif counts["warn"] >= 3:
        verdict = "多项警示：需要逐项核实后才能判断公司质量。"
    elif counts["good"] >= 3 and counts["warn"] <= 1:
        verdict = "财务质量良好，可以进入估值环节。"
    else:
        verdict = "未发现重大异常，但正面信号有限，需结合行业和生意模式判断。"
    print(f"\n结论：{verdict}")


if __name__ == "__main__":
    main()
