"""Stable pseudonyms for YouTube authors and comments in public sample reports.

A pseudonym is a keyed HMAC-SHA256 of the YouTube ID, cut to 80 bits and written in base32
(16 characters). The same channel gets the same pseudonym in every report and every video, so
networks from several videos can later be joined on it, while nobody without the key can map a
pseudonym back to a channel: channel IDs are public and enumerable, so a plain hash would not do.
80 bits keeps the chance of any collision below one in a million up to about a billion channels.

The key must never change once public samples are out, or the same author gets a new pseudonym.

What a reader sees is a name read off the pseudonym's own bits: an adjective, a noun and a two-digit
number ("느긋한 수달 42"). 100 x 100 x 90 names keep a clash between two authors of one sample unlikely
(about 0.7 expected among 1,100 authors). The words sit next to comments judged as hate speech, so they
are neutral or light, and the nouns are animals, plants and things: no person or group, and none of the
animals Korean uses as an insult or a slur (개, 돼지, 쥐, 닭, 원숭이, 여우, 늑대, 오징어, 붕어, 홍어, 벌레).
Changing the lists renames every author in every public sample at once, which is safe (the pseudonym,
the filters and the network keys do not change) but should be deliberate.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from collections.abc import Callable, Iterable

from app.core.config import Settings

_DERIVE_LABEL = b"hsr-author-pseudonym-v1"
_LOCAL_DEV_SECRET = "local-dev-only"


# Neutral or light, attributive form. Order matters: a name is an index into these lists.
ADJECTIVES = (
    "느긋한", "반짝이는", "조용한", "포근한", "상냥한", "씩씩한", "단단한", "말랑한", "보송한", "산뜻한",
    "싱그러운", "고요한", "다정한", "부지런한", "날렵한", "느릿한", "동그란", "길쭉한", "납작한", "통통한",
    "하얀", "노란", "초록빛", "은빛", "금빛", "보랏빛", "하늘빛", "분홍빛", "연둣빛", "주황빛",
    "따뜻한", "시원한", "촉촉한", "바삭한", "폭신한", "매끈한", "까슬한", "향긋한", "달콤한", "새콤한",
    "고소한", "상큼한", "아늑한", "해맑은", "밝은", "맑은", "잔잔한", "차분한", "꼼꼼한", "느슨한",
    "재빠른", "가벼운", "묵직한", "커다란", "자그마한", "기다란", "둥근", "네모난", "세모난", "동글동글한",
    "반듯한", "구불구불한", "졸린", "배부른", "호기심 많은", "수줍은", "용감한", "신중한", "엉뚱한", "명랑한",
    "쾌활한", "꿋꿋한", "너그러운", "듬직한", "귀여운", "의젓한", "소박한", "우아한", "산들거리는", "일렁이는",
    "반가운", "설레는", "두근대는", "빛나는", "은은한", "투명한", "푸근한", "넉넉한", "한가로운", "여유로운",
    "새하얀", "노릇한", "보드라운", "새파란", "말간", "깜찍한", "늠름한", "영리한", "사뿐한", "나긋한",
)

# Animals, plants and things; nothing that names a person or a group.
NOUNS = (
    "수달", "너구리", "고슴도치", "다람쥐", "해달", "펭귄", "고래", "돌고래", "물범", "해마",
    "거북", "두루미", "백로", "참새", "까치", "부엉이", "올빼미", "딱따구리", "원앙", "기러기",
    "제비", "꾀꼬리", "사슴", "노루", "토끼", "햄스터", "알파카", "코알라", "판다", "레서판다",
    "기린", "얼룩말", "코끼리", "미어캣", "카피바라", "비버", "고양이", "수리", "해파리", "불가사리",
    "소라게", "반딧불이", "나비", "잠자리", "꿀벌", "은행나무", "소나무", "단풍나무", "자작나무", "해바라기",
    "민들레", "클로버", "선인장", "수국", "튤립", "라벤더", "벚꽃", "동백", "연꽃", "도토리",
    "솔방울", "강아지풀", "갈대", "이끼", "고사리", "조약돌", "구름", "무지개", "별똥별", "물결",
    "오로라", "바람개비", "연필", "지우개", "크레파스", "공책", "종이배", "풍선", "우산", "찻잔",
    "머그컵", "주전자", "단추", "털실", "목도리", "장갑", "등대", "나침반", "망원경", "돋보기",
    "열기구", "자전거", "팽이", "방패연", "오르골", "모래시계", "손전등", "전구", "책갈피", "우체통",
)
assert len(ADJECTIVES) == len(set(ADJECTIVES)) == 100 and len(NOUNS) == len(set(NOUNS)) == 100


class Pseudonymizer:
    def __init__(self, secret: str) -> None:
        self._key = hmac.new(secret.encode("utf-8"), _DERIVE_LABEL, hashlib.sha256).digest()

    @classmethod
    def from_settings(cls, settings: Settings) -> Pseudonymizer:
        # A dedicated key wins; otherwise derive one from the BYOK encryption key, which already
        # has to stay fixed for stored API keys to keep decrypting.
        return cls(settings.author_pseudonym_key or settings.api_key_encryption_key or _LOCAL_DEV_SECRET)

    def _digest(self, kind: str, value: str) -> str:
        mac = hmac.new(self._key, f"{kind}:{value}".encode("utf-8"), hashlib.sha256).digest()
        return base64.b32encode(mac[:10]).decode("ascii").lower()

    def author(self, channel_id: str | None, snapshot_id: object) -> str:
        """Same value as the author's network node key, so the comment filter takes either."""
        return self.node_key(channel_id or f"anonymous:{snapshot_id}")

    def comment(self, comment_id: str | None) -> str | None:
        return "c" + self._digest("yt-comment", comment_id) if comment_id else None

    def node_key(self, node_key: str) -> str:
        """Network node keys are a channel ID or `anonymous:<snapshot uuid>` (app/reporting/network.py).

        An author without a channel ID gets a pseudonym that only holds within that one comment."""
        if node_key.startswith("anonymous:"):
            return "n" + self._digest("snapshot", node_key)
        return "a" + self._digest("yt-channel", node_key)

    @staticmethod
    def label(pseudonym: str) -> str:
        """A readable name for a pseudonym, e.g. "느긋한 수달 42"; the same pseudonym always reads the same."""
        bits = int.from_bytes(base64.b32decode(pseudonym[1:].upper()), "big")
        adjective = ADJECTIVES[bits % len(ADJECTIVES)]
        noun = NOUNS[(bits // len(ADJECTIVES)) % len(NOUNS)]
        number = 10 + (bits // (len(ADJECTIVES) * len(NOUNS))) % 90
        return f"{adjective} {noun} {number}"

    def mention_label(self, handle: str) -> str:
        """Name for an @handle that is not one of the report's authors; stable for that handle."""
        return self.label("m" + self._digest("yt-handle", handle.casefold()))

    def mentions(self, authors: Iterable[tuple[str | None, str | None, object]]) -> MentionRewriter:
        """Rewriter for one report, from its comments' (display name, channel ID, snapshot ID)."""
        return MentionRewriter(self, authors)

    def report_payload(self, payload: dict, rewrite: Callable[[str | None], str | None] | None = None) -> dict:
        """Report payload with the representative comments' YouTube IDs (and @handles) replaced."""
        comments = payload.get("representative_comments")
        if not comments:
            return payload
        scrub = rewrite or (lambda text: text)
        return {
            **payload,
            "representative_comments": [
                {
                    **row,
                    "youtube_comment_id": self.comment(row.get("youtube_comment_id")),
                    "text": scrub(row.get("text")),
                    "reasoning": scrub(row.get("reasoning")),
                }
                for row in comments
            ],
        }


# An @handle not glued to a word or another @, so e-mail addresses stay as they are.
MENTION = re.compile(r"(?<![\w@])@(\w[\w.\-]*\w|\w)")


class MentionRewriter:
    """Replaces @handles in public-sample text with pseudonym names.

    Comment text and the model's reasoning quote other users by handle ("@dasom-h9l2k 말이 맞네"), which
    the author pseudonyms alone would leave readable. A handle that belongs to one of the report's own
    authors becomes that author's name, so a reply still reads as addressed to someone you can find in
    the network; any other handle gets a stable name of its own.
    """

    def __init__(self, pseudonymizer: Pseudonymizer, authors: Iterable[tuple[str | None, str | None, object]]) -> None:
        self._pseudonymizer = pseudonymizer
        self._known: dict[str, str] = {}
        for display_name, channel_id, snapshot_id in authors:
            handle = (display_name or "").strip().lstrip("@").casefold()
            if handle and not any(space in handle for space in " \t\n"):
                self._known.setdefault(handle, Pseudonymizer.label(pseudonymizer.author(channel_id, snapshot_id)))

    def __call__(self, text: str | None) -> str | None:
        if not text or "@" not in text:
            return text
        return MENTION.sub(self._replace, text)

    def _replace(self, match: re.Match[str]) -> str:
        token = match.group(1)
        folded = token.casefold()
        # Korean particles can run straight on ("@dasom님"): take the longest known handle at the start.
        known = max((handle for handle in self._known if folded.startswith(handle)), key=len, default=None)
        if known is not None:
            return "@" + self._known[known] + token[len(known):]
        return "@" + self._pseudonymizer.mention_label(token)
