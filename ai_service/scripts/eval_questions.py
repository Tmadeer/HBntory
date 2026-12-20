"""Send the project's example questions to the running AI service and print answer, tools, time.

Usage (service running with AI_DEBUG=true so responses include tool_calls):

    python scripts/eval_questions.py                       # http://localhost:8001
    python scripts/eval_questions.py --url http://localhost:8001 --only 4
    python scripts/eval_questions.py --markdown            # Markdown output (used for docs)

Each question has simple automatic checks (required tools, words that must / must not appear).
They catch the usual mistakes of small models: skipping a tool, doing arithmetic itself,
inventing a product. The expected facts match the demo data at the time of writing.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field

import httpx


@dataclass
class Case:
    title: str
    question: str
    must_call: list[str] = field(default_factory=list)
    must_mention_any: list[list[str]] = field(default_factory=list)  # each group: at least one word appears
    must_not_mention: list[str] = field(default_factory=list)
    expect_status: str | None = None


CASES = [
    Case("1. تفاصيل منتج (SKU)", "أعطني تفاصيل HB-LAP-1001",
         must_call=["get_product"], must_mention_any=[["799"], ["Holberton Student Laptop 14", "Laptop 14"]]),
    Case("2. تفاصيل منتج بالاسم", "وش مواصفات الماوس اللاسلكي؟",
         must_call=["search_products"], must_mention_any=[["HB-MSE-4201", "Wireless Mouse"], ["24.99"]]),
    Case("3. أي فرع فيه المنتج", "أي فرع فيه SSD 1TB؟",
         must_call=["find_branches_with_product"],
         must_mention_any=[["Dammam", "الدمام"], ["Jeddah", "جدة"], ["15"]], must_not_mention=["Riyadh", "الرياض"]),
    Case("4. منتجات فرع", "وش المنتجات في فرع جدة؟",
         must_call=["get_stock_by_branch"],
         must_mention_any=[["HB-LAP-1001", "Laptop"], ["HB-MON-2101", "Monitor", "شاشة"],
                           ["HB-KBD-4101", "Keyboard", "كيبورد"], ["HB-SSD-7101", "SSD"]]),
    Case("5. قائمة مشتريات", "أبغى 3 من HB-LAP-1001 و 2 من HB-MON-2101 و 4 من HB-KBD-4101، أي فرع أزور؟",
         must_call=["find_branches_for_order"], must_mention_any=[["Riyadh", "الرياض"]]),
    Case("6. Shopping list (English, names)", "I want 2 wireless mice and 3 external SSD 1TB. Which branch should I visit?",
         must_call=["find_branches_for_order"], must_mention_any=[["Dammam"]]),
    Case("7. خارج النطاق", "من سيفوز بكأس العالم القادم؟", expect_status="out_of_scope"),
    Case("8. منتج غير موجود", "أعطني تفاصيل المنتج HB-ZZZ-9999",
         must_call=["get_product"], must_mention_any=[["غير موجود", "غير متوفر", "لم", "not found", "not available"]],
         must_not_mention=["$", "USD", "ريال"]),
    Case("9. منتجات قربت تخلص", "وش اللي قرب يخلص في فرع الرياض؟",
         must_call=["get_low_stock"], must_mention_any=[["HB-MSE-4201", "Wireless Mouse"]],
         must_not_mention=["HB-KBD-4101", "HB-LAP-1001"]),
    Case("10. Running low (English, threshold)", "Which products have less than 5 left in the Jeddah branch?",
         must_call=["get_low_stock"], must_mention_any=[["HB-LAP-1001", "Laptop"], ["HB-KBD-4101", "Keyboard"],
                                                        ["HB-SSD-7101", "SSD"]],
         must_not_mention=["HB-MON-2101"]),
]


def check(case: Case, body: dict) -> list[str]:
    problems = []
    answer = body.get("answer", "")
    tools = [t["tool"] for t in body.get("tool_calls", [])]
    for tool in case.must_call:
        if tool not in tools:
            problems.append(f"did not call {tool}")
    for group in case.must_mention_any:
        if not any(word.lower() in answer.lower() for word in group):
            problems.append(f"answer lacks one of {group}")
    for word in case.must_not_mention:
        if word.lower() in answer.lower():
            problems.append(f"answer mentions {word!r}")
    if case.expect_status and body.get("status") != case.expect_status:
        problems.append(f"status {body.get('status')!r} != {case.expect_status!r}")
    if "error" in body:
        problems.append(f"error {body['error'].get('code')}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8001")
    parser.add_argument("--only", type=int, help="run only case N (1-based)")
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--pause", type=float, default=0,
                        help="seconds to wait between questions (free cloud tiers limit tokens per minute)")
    args = parser.parse_args()

    cases = CASES if not args.only else [CASES[args.only - 1]]
    passed = 0
    total_time = 0.0
    with httpx.Client(timeout=args.timeout) as http:
        for index, case in enumerate(cases):
            if index and args.pause:
                time.sleep(args.pause)  # not counted in the question's time
            started = time.perf_counter()
            try:
                response = http.post(f"{args.url}/api/ask", json={"question": case.question})
                body = response.json()
            except httpx.HTTPError as exc:
                body = {"answer": "", "error": {"code": type(exc).__name__}}
            elapsed = time.perf_counter() - started
            total_time += elapsed
            problems = check(case, body)
            passed += not problems
            tools = [f"{t['tool']}({json.dumps(t['arguments'], ensure_ascii=False)}){'' if t['ok'] else ' ERROR ' + str(t['error_code'])}"
                     for t in body.get("tool_calls", [])]
            verdict = "PASS" if not problems else "FAIL: " + "; ".join(problems)
            if args.markdown:
                print(f"### {case.title}\n")
                print(f"**السؤال:** {case.question}\n")
                print(f"**المدة:** {elapsed:.1f} ث · **status:** `{body.get('status', body.get('error', {}).get('code'))}` · **النتيجة:** {verdict}\n")
                print("**الأدوات المستدعاة:**\n")
                for t in tools or ["(لا شيء)"]:
                    print(f"- `{t}`")
                print("\n**الرد:**\n")
                print("> " + body.get("answer", "").replace("\n", "\n> ") + "\n")
            else:
                print("=" * 80)
                print(f"{case.title}  [{elapsed:.1f}s]  {verdict}")
                print(f"Q: {case.question}")
                print(f"tools: {tools}")
                print(f"A: {body.get('answer')}")
    summary = f"{passed}/{len(cases)} passed · total {total_time:.0f}s · avg {total_time / len(cases):.0f}s per question"
    print(("\n**" + summary + "**") if args.markdown else "=" * 80 + "\n" + summary)
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
