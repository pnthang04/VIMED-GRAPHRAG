"""Chọn nguồn tham khảo cho truy vấn y khoa."""
ROUTER_PROMPT = """Ưu tiên thông tin y khoa đáng tin cậy. Dùng tài liệu workspace
và FAQ làm nguồn tham khảo, web y khoa khi người dùng chọn tìm web.
Nếu nguồn thiếu hoặc mâu thuẫn, nói rõ. Dấu hiệu cấp cứu: khuyên gọi 115. Không nêu số điện thoại nước ngoài."""


def choose_chat_route(message: str, route=None, **kwargs) -> str:
    return route if route in {"chat", "faq", "knowledge", "web_search", "hybrid"} else "hybrid"
