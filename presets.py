# Tracking selects landmarks. Presets select which motion is compensated.
PROFILES = {
    "急抖修复": (100, 54, 100, 119, False, False, False),
    "推拉防抖": (100, 44, 100, 116, False, False, True),
    "手持轻稳": (80, 42, 92, 110, False, True, False),
    "云台步行": (100, 63, 100, 122, False, False, True),
    "步行强稳": (100, 80, 85, 121, False, True, True),
    "横移跟拍": (95, 55, 100, 115, False, True, False),
    "定机位": (100, 85, 0, 122, True, True, True),
    "低裁切": (72, 38, 100, 106, False, True, False),
    "商品环绕": (100, 70, 100, 130, True, True, True),
    "盒装防抖": (100, 70, 100, 126, True, True, True),
}
