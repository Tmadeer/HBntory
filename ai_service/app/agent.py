"""One agent with tool use. Tools come from the MCP server (list_tools) and are called only there.

Guards in code (not only in the prompt):
- every in-scope answer must rest on at least one tool call, otherwise the model is asked again,
  and if it still answers from memory the customer gets "could not verify";
- at most `max_tool_calls` tool calls per question;
- out-of-scope questions get a fixed reply (the model only says OUT_OF_SCOPE);
- a SKU that the customer did not write and no tool returned is refused, in tool arguments
  and in the final answer (small models sometimes invent SKUs);
- branch and product names are put back exactly as the tools returned them (no garbling);
- internal names (tools, error codes, SQL) are scrubbed from the final answer;
- field names from tool results (discontinued, unit_price, supplier_id, ...) never reach the
  customer: the catalog status is written in words and the other keys become plain labels.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from .llm import LlmProvider, ToolResult
from .mcp_tools import RecordingToolbox, ToolCallRecord, Toolbox

log = logging.getLogger("ai_service.agent")

OUT_OF_SCOPE_MARKER = "OUT_OF_SCOPE"
ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
# SKU shape used by the catalog (HB-LAP-1001). Used to catch invented SKUs.
SKU_RE = re.compile(r"\b[A-Z]{2,5}-[A-Z]{2,5}-\d{3,6}\b", re.IGNORECASE)

SYSTEM_PROMPT = """\
You are the customer assistant of HBntory, a retail company with several branches.
You ONLY answer questions about: product details, which branch has a product, what a branch has
in stock, which products are running low in a branch, and which branch to visit for a shopping
list. Use the tools to get every fact.

STRICT RULES
1. Every product name, price, detail, quantity and branch in your answer must come from a tool
   result in THIS conversation. Never use your own knowledge about products, prices or stock.
2. Never invent a SKU, product, branch or number. Use only SKUs written by the customer or
   returned by a tool. If a tool returns an "error" or an empty list, say that this information
   is not available (or the product was not found). Do not guess.
3. If the question is not about HBntory products, stock or branches (for example politics,
   sports, programming, competitors' prices, general knowledge, chit-chat), reply with exactly:
   OUT_OF_SCOPE
4. Reply in the customer's language (Arabic question -> Arabic answer, English -> English).
   But copy product names, brands, categories, SKUs, branch names, descriptions and tags EXACTLY
   as the tools return them, in English letters. Never translate, transliterate or rephrase them:
   write "Riyadh Center" and "Holberton Student Laptop 14", not an Arabic version.
5. Never mention tools, function names, databases, SQL, JSON, error codes or other technical
   details. Talk like a shop assistant.
6. Be short and clear. Use a short list when it helps.
7. Never write the field names of the tool results (for example discontinued, unit_price, currency,
   supplier_id, supplier_name, product_sku, branch_id, weight_kg, updated_at, total_quantity) and
   never write true/false. Use plain words instead: price, supplier, weight, last updated.
   Do not show internal ids (supplier_id, branch_id, id).
8. The "discontinued" field is the CATALOG status, not stock. Write it as:
   - discontinued false -> Arabic: "منتج مستمر في الكتالوج", English: "Active in the catalog"
   - discontinued true  -> Arabic: "متوقف عن البيع", English: "Discontinued (no longer sold)"
   Never call the catalog status "available" or "متوفر": whether a branch has the product comes
   only from the stock tools (find_branches_with_product, get_stock_by_branch).

THE DATA IS IN ENGLISH
Product names and branch names are stored in English. Before calling a tool, translate the
customer's product words and city names into short English keywords, for example:
ماوس لاسلكي -> wireless mouse, لابتوب -> laptop, شاشة -> monitor, كيبورد -> keyboard,
جدة -> Jeddah, الرياض -> Riyadh, الدمام -> Dammam.

HOW TO ANSWER
- If the customer writes a SKU (like HB-LAP-1001), use it directly: do not search for it.
- Product named by words: call search_products with English keywords to find its SKU. If nothing
  is found, try one simpler keyword once (e.g. "mouse"). If still nothing, say it was not found.
  If several different products match, list them and ask which one the customer means.
- Product details: get_product(sku).
- Which branch has a product: you MUST call find_branches_with_product(sku) before answering.
  Answer with the branch names and quantities from its result only.
- What a branch has: get_stock_by_branch(branch) with the English city or branch name; if it says
  the branch was not found, call it again with a name from the list it gives. Then call
  list_products(limit=100) once to get the names of those SKUs. Show name, SKU and quantity.
- Products running low in a branch ("what is running out in the Riyadh branch?", "وش اللي قرب
  يخلص في فرع الرياض؟"): call get_low_stock(branch, threshold). For branch pass just the English
  city name (Riyadh, Jeddah, Dammam): do not guess a full branch name. Use the default threshold
  3 unless the customer gives a number ("less than 5" -> threshold=5). Then call
  list_products(limit=100) once to get the names of those SKUs.
  Answer: first say these products are running low (quantity below the threshold) in that
  branch, then list them in the SAME order as get_low_stock (lowest quantity first), each as
  English name (SKU) - quantity, e.g. "Wireless Mouse (HB-MSE-4201) - 1". Copy the English
  names exactly: write "Wireless Mouse", never an Arabic translation such as "ماوس لاسلكي".
  If the list is empty, say that no product is running low in that branch.
- Shopping list with several products and quantities: find the SKU of each product, then call
  find_branches_for_order ONCE with all items [{sku, quantity}, ...]. Do NOT add or compare
  quantities yourself: answer from its result (single_branch_options, multi_branch_plan,
  closest_branches, unavailable_items, summary).
"""

GROUNDING_NOTE = (
    "You answered without calling any tool, so your answer cannot be trusted. Call the tools now: "
    "for a product named in words, call search_products with short English keywords "
    "(e.g. wireless mouse, laptop, monitor); for a SKU call get_product or "
    "find_branches_with_product; for a branch call get_stock_by_branch with the English city name. "
    "Reply OUT_OF_SCOPE only if the question is not about HBntory products, stock or branches."
)

NAMES_NOTE = (
    "Before answering, call list_products with limit=100 once to get the exact English names of the "
    "SKUs in this branch, and show each product as: name (SKU) - quantity."
)

# Tools that return a branch's SKUs (quantities only): a later catalog page is trimmed to these SKUs.
BRANCH_SKU_TOOLS = ("get_stock_by_branch", "get_low_stock")

LIMIT_NOTE = "Tool call limit reached. Answer now using only the tool results you already have."


def unverified_sku_error(skus: list[str]) -> str:
    return json.dumps({"error": {"code": "unverified_sku", "message": (
        f"SKU {', '.join(skus)} was not written by the customer and was not returned by any tool. "
        "Never invent SKUs: find the real SKU with search_products first.")}})


def only_branch_products(content: str, branch_skus: set[str], low_stock: LowStock | None = None) -> str:
    """Keep only the branch's SKUs from a catalog page: the model needs ~4 names, not 40 products.

    A full catalog page is ~2,000 tokens, which a CPU model needs minutes to read.
    After get_low_stock, the entries keep its order (lowest quantity first) and carry the quantity,
    with a note that they are running low: the model writes its answer from this last result.
    """
    try:
        data = json.loads(content)
    except ValueError:
        return content
    products = data.get("products") if isinstance(data, dict) else None
    if not isinstance(products, list):
        return content
    keep = [{k: p.get(k) for k in ("sku", "name", "category", "unit_price", "currency", "discontinued")}
            for p in products if str(p.get("sku", "")).upper() in branch_skus]
    note = "Catalog entries for the SKUs of this branch."
    if low_stock and low_stock.order:
        rank = {sku: i for i, sku in enumerate(low_stock.order)}
        keep.sort(key=lambda p: rank.get(str(p["sku"]).upper(), len(rank)))
        for p in keep:
            p["quantity"] = low_stock.quantities.get(str(p["sku"]).upper())
        note = (f"These products are RUNNING LOW in {low_stock.branch} (quantity below {low_stock.threshold}), "
                "lowest quantity first. Say they are running low, keep this order, and show each as: "
                "English name (SKU) - quantity.")
    return json.dumps({"note": note, "products": keep}, ensure_ascii=False, separators=(",", ":"))


@dataclass
class LowStock:
    """What get_low_stock returned: SKU order (lowest first), quantities, branch and threshold."""
    order: list[str] = field(default_factory=list)
    quantities: dict[str, int] = field(default_factory=dict)
    branch: str = "this branch"
    threshold: int = 3

    @classmethod
    def from_result(cls, content: str) -> LowStock | None:
        try:
            data = json.loads(content)
        except ValueError:
            return None
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return None
        order = [str(i.get("sku", "")).upper() for i in items if isinstance(i, dict) and i.get("sku")]
        quantities = {str(i["sku"]).upper(): i.get("quantity") for i in items if isinstance(i, dict) and i.get("sku")}
        branch = (data.get("branch") or {}).get("name") or "this branch"
        return cls(order, quantities, branch, data.get("threshold") or 3)


def answer_sku_note(skus: list[str]) -> str:
    return (f"Your answer mentions {', '.join(skus)}, which no tool returned. Answer again using only "
            "products and SKUs from the tool results; if the product was not found, say so.")

OUT_OF_SCOPE_AR = (
    "عذراً، أستطيع المساعدة فقط في أسئلة منتجات ومخزون فروع HBntory، مثل:\n"
    "• تفاصيل منتج (مثال: أعطني تفاصيل HB-LAP-1001)\n"
    "• أي فرع يتوفر فيه منتج (مثال: أي فرع فيه SSD 1TB؟)\n"
    "• المنتجات المتوفرة في فرع (مثال: وش المنتجات في فرع جدة؟)\n"
    "• أي فرع أزور لقائمة مشتريات (مثال: أبغى 3 لابتوب و2 شاشة، أي فرع أزور؟)"
)
OUT_OF_SCOPE_EN = (
    "Sorry, I can only help with HBntory products and branch stock, for example:\n"
    "• product details (e.g. \"details of HB-LAP-1001\")\n"
    "• which branch has a product (e.g. \"which branch has the 1TB SSD?\")\n"
    "• what a branch has in stock (e.g. \"what does the Jeddah branch have?\")\n"
    "• which branch to visit for a shopping list (e.g. \"I need 3 laptops and 2 monitors\")"
)
NOT_VERIFIED_AR = "عذراً، لم أتمكن من التحقق من هذه المعلومة الآن، فهي غير متوفرة حالياً."
NOT_VERIFIED_EN = "Sorry, I could not verify this information right now, so it is not available."

INTERNAL_WORDS = [
    "list_products", "get_product", "search_products", "list_branches", "get_stock_by_branch", "get_low_stock",
    "find_branches_with_product", "find_branches_for_order", "product_not_found", "product_api_unavailable",
    "product_api_timeout", "database_unavailable", "branch_not_found", "invalid_input", "structured_content",
    "tool_call", "hbntory_readonly", "MCP server",
]
INTERNAL_RE = re.compile("|".join(re.escape(w) for w in INTERNAL_WORDS), re.IGNORECASE)


# --- field names from tool results ----------------------------------------------------------

STATUS_PHRASES = {
    False: {"ar": "منتج مستمر في الكتالوج", "en": "Active in the catalog"},
    True: {"ar": "متوقف عن البيع", "en": "Discontinued (no longer sold)"},
}
STATUS_LABEL = {"ar": "الحالة", "en": "Status"}
# Labels a model uses for the catalog status line ("الحالة: ..."), compared after normalising.
STATUS_LABELS = {"الحالة", "حالة المنتج", "الحالة في الكتالوج", "حالة الكتالوج", "التوفر", "الحاله",
                 "status", "product status", "catalog status", "availability", "discontinued"}
# Words that show a status line is about the catalog status (so it may be rewritten from the data).
STATUS_VALUE_RE = re.compile(r"متوفر|متاح|مستمر|متوقف|معلق|مُعلّق|مُعلق|نشط|true|false|available|active|"
                             r"discontinued|in stock|yes|no|نعم|لا", re.IGNORECASE)
DISCONTINUED_KV_RE = re.compile(
    r"[\"'`]?\bdiscontinued\b[\"'`]?\s*[:=]\s*[\"'`]?(true|false|yes|no)\b[\"'`]?", re.IGNORECASE)
STATUS_GLOSS_RE = re.compile(r"(" + "|".join(re.escape(p["ar"]) for p in STATUS_PHRASES.values()) + r")\s*\([^)\n]*\)")
DISCONTINUED_WORD_RE = re.compile(r"[\"'`]?\bdiscontinued\b[\"'`]?", re.IGNORECASE)
LINE_LABEL_RE = re.compile(
    r"^(?P<prefix>\s*(?:[-•*]|\d+[.)])?\s*)(?P<label>(?:\*\*)?[^:\n*]{1,40}?(?:\*\*)?)"
    r"(?P<colon>\s*:(?:\*\*)?\s*)(?P<value>.*)$")

# Keys shown as a plain label in the answer's language.
FIELD_LABELS = {
    "unit_price": ("السعر", "price"),
    "supplier_name": ("المورد", "supplier"),
    "updated_at": ("آخر تحديث", "last updated"),
    "weight_kg": ("الوزن (كجم)", "weight (kg)"),
    "total_quantity": ("الكمية الإجمالية", "total quantity"),
    "missing_units": ("الكمية الناقصة", "missing units"),
    "unavailable_items": ("منتجات كميتها غير كافية", "items without enough stock"),
    "single_branch_options": ("فروع تغطي الطلب كاملاً", "branches that cover the whole order"),
    "multi_branch_plan": ("خطة من أكثر من فرع", "plan across several branches"),
    "closest_branches": ("أقرب الفروع لتغطية الطلب", "closest branches"),
    "branch_count": ("عدد الفروع", "number of branches"),
    "product_sku": ("SKU", "SKU"),
    "threshold": ("الحد", "threshold"),
    "currency": ("العملة", "currency"),
}
# Internal keys whose "key: value" is removed altogether (ids and paging flags).
DROP_KEYS = ["supplier_id", "branch_id", "product_id", "category_id", "single_branch_available",
             "covers_all", "has_more", "next_offset"]
DROP_KV_RE = re.compile(
    r"\(?\s*[\"'`]?\b(?:" + "|".join(DROP_KEYS) + r")\b[\"'`]?\s*[:=]\s*[^,،;\n)]*\)?\s*[,،;]?\s*"
    r"|\(?\b(?:id)\s*[:=]\s*\d+\)?\s*[,،;]?\s*", re.IGNORECASE)
DROP_WORD_RE = re.compile(r"[\"'`]?\b(?:" + "|".join(DROP_KEYS) + r")\b[\"'`]?", re.IGNORECASE)
LABEL_KEY_RE = re.compile(r"[\"'`]?\b(" + "|".join(FIELD_LABELS) + r")\b[\"'`]?", re.IGNORECASE)
# "(unit_price)" after the value it names: just remove it.
KEY_ONLY_PARENS_RE = re.compile(r"\s*\(\s*[\"'`]?(?:" + "|".join(FIELD_LABELS) + r")[\"'`]?\s*\)", re.IGNORECASE)


def _status_from(match_value: str) -> bool:
    return match_value.lower() in ("true", "yes")


def _norm_label(label: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*\"'`]", "", label)).strip().lower()


def clean_fields(answer: str, arabic: bool, catalog_status: dict[str, bool] | None = None) -> str:
    """Remove field names of tool results from the answer and word the catalog status.

    - "discontinued: false" (any form) -> "منتج مستمر في الكتالوج" / "Active in the catalog",
      "discontinued: true" -> "متوقف عن البيع" / "Discontinued (no longer sold)".
    - When exactly one product's status is known from get_product, a status line ("الحالة: متوفر")
      is rewritten from that data, so the catalog status is never worded as stock availability.
    - unit_price, supplier_name, ... become plain labels; ids (supplier_id, branch_id) are removed.
    """
    lang = "ar" if arabic else "en"
    known = None
    if catalog_status and len(set(catalog_status.values())) == 1:
        known = next(iter(catalog_status.values()))
    changed = False
    lines = []
    for line in answer.split("\n"):
        original = line
        kv = DISCONTINUED_KV_RE.search(line)
        lab = LINE_LABEL_RE.match(line)
        label_norm = _norm_label(lab.group("label")) if lab else ""
        if lab and label_norm in STATUS_LABELS and (kv or STATUS_VALUE_RE.search(lab.group("value"))):
            value = _status_from(kv.group(1)) if kv else known
            if not kv and label_norm == "discontinued":  # "**discontinued**: true"
                raw = re.search(r"\b(true|false|yes|no)\b", lab.group("value"), re.IGNORECASE)
                value = _status_from(raw.group(1)) if raw else value
            if value is not None:
                label = lab.group("label").strip()
                if label_norm == "discontinued":  # the key itself was the label
                    label = f"**{STATUS_LABEL[lang]}**" if label.startswith("**") else STATUS_LABEL[lang]
                line = f"{lab.group('prefix')}{label}{lab.group('colon').rstrip()} {STATUS_PHRASES[value][lang]}"
        elif kv:
            line = line[:kv.start()] + STATUS_PHRASES[_status_from(kv.group(1))][lang] + line[kv.end():]
        if arabic:  # a bare English "discontinued" inside an Arabic answer
            line = DISCONTINUED_WORD_RE.sub(STATUS_PHRASES[True]["ar"], line)
            # The phrase is complete on its own: drop a gloss after it, e.g. "(لا يُباع anymore)".
            line = STATUS_GLOSS_RE.sub(r"\1", line)
        line = DROP_KV_RE.sub("", line)
        line = DROP_WORD_RE.sub("", line)
        line = KEY_ONLY_PARENS_RE.sub("", line)
        line = LABEL_KEY_RE.sub(lambda m: FIELD_LABELS[m.group(1).lower()][0 if arabic else 1], line)
        line = re.sub(r"\(\s*\)", "", line)
        line = re.sub(r"[ \t]{2,}", " ", line).rstrip()
        if line != original:
            changed = True
            if re.fullmatch(r"\s*(?:[-•*]|\d+[.)])?\s*[:،,]?\s*", line):
                continue  # nothing left on this list line
        lines.append(line)
    if changed:
        log.warning("field names removed from an answer")
    return "\n".join(lines)


def catalog_status_of(content: str) -> dict[str, bool]:
    """{sku: discontinued} from a get_product result."""
    try:
        data = json.loads(content)
    except ValueError:
        return {}
    if isinstance(data, dict) and isinstance(data.get("discontinued"), bool) and data.get("sku"):
        return {str(data["sku"]).upper(): data["discontinued"]}
    return {}


def is_arabic(text: str) -> bool:
    return bool(ARABIC_RE.search(text))


LATIN_RE = re.compile(r"[A-Za-z]")
MIXED_WORD_RE = re.compile(r"[^\s()\[\]*،,.:;!?\"'«»]*(?:[\u0600-\u06FF][A-Za-z]|[A-Za-z][\u0600-\u06FF])[^\s()\[\]*،,.:;!?\"'«»]*")


def collect_names(content: str, names: set[str], branch_names: set[str] | None = None) -> None:
    """Branch and product names exactly as a tool returned them (JSON objects with a name)."""
    try:
        data = json.loads(content)
    except ValueError:
        return

    def walk(node) -> None:
        if isinstance(node, dict):
            name = node.get("name")
            if isinstance(name, str) and name.strip() and ("branch_id" in node or "sku" in node):
                names.add(name.strip())
                if branch_names is not None and "branch_id" in node:
                    branch_names.add(name.strip())
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)


def fix_names(answer: str, names: set[str], branch_names: set[str] | None = None) -> str:
    """Put names back exactly as the tools wrote them.

    Small models sometimes change a name's case ("riyadh center") or start it in Arabic letters
    and finish it in Latin ones ("رiyadh center"). Both are replaced by the exact name.
    """
    for name in sorted(names, key=len, reverse=True):
        tokens = name.split()
        # 1. Same words, different case / spacing.
        pattern = re.compile(r"(?<![A-Za-z])" + r"\s+".join(re.escape(t) for t in tokens) + r"(?![A-Za-z])", re.IGNORECASE)
        answer = pattern.sub(name, answer)
        first, rest = tokens[0], tokens[1:]
        # 2. Branch name with its first word translated, after "فرع":
        #    "فرع الرياض Center" / "فرع جدة Corniche" -> "فرع Riyadh Center".
        if rest and branch_names and name in branch_names:
            translated = re.compile(r"(فرع\s+)[\u0600-\u06FF]+\s+" + r"\s+".join(re.escape(t) for t in rest)
                                    + r"(?![A-Za-z])", re.IGNORECASE)
            answer, count = translated.subn(lambda m: m.group(1) + name, answer)
            if count:
                log.warning("fixed a half-translated name -> %s", name)
        # 3. First word broken across scripts, e.g. "رiyadh center" -> "Riyadh Center".
        if not LATIN_RE.search(first):
            continue
        rest_re = "".join(r"\s+" + re.escape(t) for t in rest)
        for match in list(MIXED_WORD_RE.finditer(answer)):
            latin = "".join(ch for ch in match.group(0) if ch.isascii() and ch.isalpha())
            if len(latin) >= 3 and first.lower().endswith(latin.lower()):
                tail = re.match(rest_re, answer[match.end():], re.IGNORECASE) if rest else None
                if rest and not tail:
                    continue
                end = match.end() + (tail.end() if tail else 0)
                answer = answer[:match.start()] + name + answer[end:]
                log.warning("fixed a garbled name -> %s", name)
                break
    return answer


def scrub(answer: str) -> str:
    if not INTERNAL_RE.search(answer):
        return answer
    log.warning("internal words removed from an answer")
    cleaned = INTERNAL_RE.sub("", answer)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


@dataclass
class AgentResult:
    answer: str
    status: str                        # ok | out_of_scope | not_verified | partial
    tool_calls: list[ToolCallRecord] = field(default_factory=list)


class Agent:
    def __init__(self, provider: LlmProvider, max_tool_calls: int = 8):
        self.provider = provider
        self.max_tool_calls = max_tool_calls

    async def answer(self, question: str, toolbox: Toolbox) -> AgentResult:
        recorder = RecordingToolbox(toolbox)
        arabic = is_arabic(question)
        session = self.provider.start(SYSTEM_PROMPT, question, recorder.specs)
        seen_skus = {m.upper() for m in SKU_RE.findall(question)}
        branch_skus: set[str] = set()
        low_stock: LowStock | None = None
        known_names: set[str] = set()
        known_branches: set[str] = set()
        catalog_status: dict[str, bool] = {}
        nudged = False
        sku_nudged = False
        names_nudged = False
        limit_hit = False

        while True:
            turn = await session.next_turn()

            if turn.tool_calls and not limit_hit:
                results: list[ToolResult] = []
                for call in turn.tool_calls:
                    if len(recorder.records) >= self.max_tool_calls:
                        limit_hit = True
                        results.append(ToolResult(call, json.dumps({"error": {"code": "limit", "message": LIMIT_NOTE}}), True))
                        continue
                    invented = sorted({m.upper() for m in SKU_RE.findall(json.dumps(call.arguments))} - seen_skus)
                    if invented:
                        log.warning("refused invented SKU(s) %s for tool %s", invented, call.name)
                        recorder.records.append(ToolCallRecord(call.name, call.arguments, False, 0, "unverified_sku"))
                        results.append(ToolResult(call, unverified_sku_error(invented), True))
                        continue
                    outcome = await recorder.call(call.name, call.arguments)
                    seen_skus |= {m.upper() for m in SKU_RE.findall(outcome.content)}
                    if outcome.ok:
                        collect_names(outcome.content, known_names, known_branches)
                        if call.name == "get_product":
                            catalog_status.update(catalog_status_of(outcome.content))
                    content = outcome.content
                    if outcome.ok and call.name in BRANCH_SKU_TOOLS:
                        branch_skus |= {m.upper() for m in SKU_RE.findall(content)}
                        if call.name == "get_low_stock":
                            low_stock = LowStock.from_result(content)
                    elif outcome.ok and call.name == "list_products" and branch_skus:
                        content = only_branch_products(content, branch_skus, low_stock)
                    results.append(ToolResult(call, content, not outcome.ok))
                session.add_tool_results(results)
                if limit_hit:
                    session.add_user_note(LIMIT_NOTE)
                continue

            text = turn.text.strip()
            if text.upper().strip(" .\"'`") == OUT_OF_SCOPE_MARKER or (
                OUT_OF_SCOPE_MARKER in text and not recorder.records
            ):
                return AgentResult(OUT_OF_SCOPE_AR if arabic else OUT_OF_SCOPE_EN, "out_of_scope", recorder.records)

            if not recorder.records:
                if not nudged:
                    nudged = True
                    session.add_user_note(GROUNDING_NOTE)
                    continue
                return AgentResult(NOT_VERIFIED_AR if arabic else NOT_VERIFIED_EN, "not_verified", recorder.records)

            if not text:
                return AgentResult(NOT_VERIFIED_AR if arabic else NOT_VERIFIED_EN, "not_verified", recorder.records)

            # Branch contents / low stock: the exact product names must come from the catalog, not be
            # guessed. (An empty low-stock list has no names to fetch.)
            called = [r.tool for r in recorder.records if r.ok]
            needs_names = "get_stock_by_branch" in called or ("get_low_stock" in called and branch_skus)
            if (needs_names and not names_nudged and not limit_hit
                    and not {"list_products", "get_product", "search_products"} & set(called)):
                names_nudged = True
                session.add_user_note(NAMES_NOTE)
                continue

            invented = sorted({m.upper() for m in SKU_RE.findall(text)} - seen_skus)
            if invented:
                log.warning("answer mentioned unverified SKU(s) %s", invented)
                if not sku_nudged:
                    sku_nudged = True
                    session.add_user_note(answer_sku_note(invented))
                    continue
                return AgentResult(NOT_VERIFIED_AR if arabic else NOT_VERIFIED_EN, "not_verified", recorder.records)

            any_failed = any(not r.ok for r in recorder.records)
            status = "partial" if (any_failed or limit_hit) else "ok"
            cleaned = clean_fields(fix_names(text, known_names, known_branches), arabic, catalog_status)
            return AgentResult(scrub(cleaned), status, recorder.records)
