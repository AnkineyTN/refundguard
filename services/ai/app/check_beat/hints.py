"""The fixed Vietnamese hint of every ``hint_code`` (docs/contracts/ai.md section 5).

The model never writes a hint. Code picks the sentence of the first reason a beat does not pass.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.schemas.generated import HintCode

HINT_VI: Mapping[HintCode, str] = {
    HintCode.product_not_visible: "Chưa thấy đủ sản phẩm trong khung hình. Hãy đưa sản phẩm vào giữa khung.",
    HintCode.whole_product_not_visible: "Sản phẩm chưa nằm trọn trong khung hình. Hãy lùi máy ra một chút.",
    HintCode.hand_not_visible: "Chưa thấy tay trong khung hình. Hãy đưa tay vào khung theo hướng dẫn.",
    HintCode.finger_count_mismatch: "Số ngón tay chưa đúng. Hãy giơ đúng số ngón tay theo hướng dẫn.",
    HintCode.wrong_hand_side: "Tay chưa ở đúng bên. Hãy đặt tay ở bên trái hoặc phải của sản phẩm theo hướng dẫn.",
    HintCode.not_pointing: "Chưa thấy ngón trỏ chỉ vào đúng chỗ. Hãy chỉ thẳng vào vị trí được yêu cầu.",
    HintCode.wrong_point_direction: "Hướng chỉ chưa đúng. Hãy đưa ngón trỏ vào từ đúng mép khung hình theo hướng dẫn.",
    HintCode.damage_not_visible: "Chưa thấy rõ chỗ cần chụp. Hãy đưa máy lại gần và giữ cho chỗ đó rõ nét.",
    HintCode.view_not_changed: "Góc chụp chưa thay đổi. Hãy xoay sản phẩm để thấy một mặt khác.",
    HintCode.wrong_rotation: "Hướng xoay chưa đúng. Hãy xoay sản phẩm sang đúng phía theo hướng dẫn.",
    HintCode.different_object: "Vật trong khung chưa giống với ảnh chụp trước. Hãy chụp đúng sản phẩm đó.",
    HintCode.code_unreadable: "Chưa đọc được mã viết tay. Hãy viết to, rõ và giữ tờ giấy trong khung.",
    HintCode.code_mismatch: "Mã viết tay chưa đúng. Hãy viết đúng mã theo hướng dẫn.",
    HintCode.label_not_visible: "Chưa đọc được nhãn cỡ. Hãy đưa máy lại gần nhãn và giữ cho chữ rõ nét.",
    HintCode.blurry: "Ảnh bị mờ. Hãy giữ máy thật vững rồi chụp lại.",
    HintCode.dark: "Ảnh quá tối. Hãy chụp ở nơi đủ sáng.",
    HintCode.too_far: "Máy đang quá xa. Hãy đưa máy lại gần hơn.",
    HintCode.obstructed: "Khung hình đang bị che. Hãy bỏ vật che khỏi ống kính và khỏi sản phẩm.",
    HintCode.screen_detected: "Có dấu hiệu chụp lại từ màn hình hoặc ảnh in. Hãy chụp trực tiếp sản phẩm thật.",
    HintCode.service_busy: "Hệ thống đang bận. Hãy thử lại sau ít giây.",
    HintCode.late: "Đã quá thời gian của nhịp này.",
}


def hint_text(code: HintCode) -> str:
    """The sentence for ``code``."""
    return HINT_VI[code]
