import os
import re
import time
from collections import Counter
from typing import List, Dict

from dotenv import load_dotenv
import vk_api

TAG_RE = re.compile(r"#([\w\d_]+)", flags=re.UNICODE)


def extract_hashtags(text: str) -> List[str]:
    if not text:
        return []
    return [f"#{m.group(1).lower()}" for m in TAG_RE.finditer(text)]


def vk_session_from_env() -> vk_api.VkApi:
    load_dotenv()
    token = os.getenv("VK_ACCESS_TOKEN") or ""
    if not token:
        raise RuntimeError("Нет VK_ACCESS_TOKEN в .env")
    return vk_api.VkApi(token=token)


def fetch_all_posts(vk: vk_api.VkApi, group_id: int, sleep_sec: float = 0.35) -> List[Dict]:
    """Скачать все посты паблика (максимум 100000 по лимиту API)."""
    owner_id = -int(group_id)

    first = vk.method("wall.get", {"owner_id": owner_id, "count": 1})
    total_count = first.get("count", 0)
    print(f"[i] Всего постов в паблике: {total_count}")

    items = []
    offset = 0
    per_call = 100

    while offset < total_count and offset < 100000:
        resp = vk.method("wall.get", {
            "owner_id": owner_id,
            "count": per_call,
            "offset": offset
        })
        batch = resp.get("items", [])
        if not batch:
            break

        items.extend(batch)
        offset += len(batch)
        print(f"[i] Загружено {offset}/{total_count}")
        time.sleep(sleep_sec)

    return items


def parse_exclude_from_env() -> List[str]:
    raw = os.getenv("VK_HASHTAG_EXCLUDE", "")
    if not raw.strip():
        return []

    return [
        f"#{tag.strip().lower()}"
        for tag in raw.split(",")
        if tag.strip()
    ]


def count_hashtags(posts: List[Dict], exclude: List[str] = None) -> Counter:
    excl = set(exclude or [])
    counter = Counter()

    for it in posts:
        tags = extract_hashtags(it.get("text", ""))
        for tag in tags:
            if tag not in excl:
                counter[tag] += 1

    return counter


def main():
    load_dotenv()

    group_id = int(os.getenv("VK_GROUP_ID", "0") or "0")
    if not group_id:
        raise RuntimeError("Нет VK_GROUP_ID в .env")

    vk = vk_session_from_env()
    posts = fetch_all_posts(vk, group_id)

    print(f"[i] Загружено всего {len(posts)} постов")

    exclude_list = parse_exclude_from_env()
    print(f"[i] Исключённые теги: {exclude_list}")

    cnt = count_hashtags(posts, exclude=exclude_list)

    print("\n=== ТОП ХЭШТЕГОВ ===")
    for tag, c in cnt.most_common(50):
        print(f"{tag:20} {c}")

    print(f"\n[i] Уникальных тегов: {len(cnt)}. Всего вхождений: {sum(cnt.values())}")


if __name__ == "__main__":
    main()
