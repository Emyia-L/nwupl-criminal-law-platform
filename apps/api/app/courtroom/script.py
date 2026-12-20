# One round per participant in each teacher-reviewed stage.
LINES = {
    "preparation": {"judge": "请核对席位与本次展示的材料范围。"},
    "opening": {
        "judge": "开庭。请控辩双方说明主张。",
        "prosecutor": "控方请求查明关键行为的经过。",
        "defender": "辩方请求区分已有证据和仍需证明的事实。",
    },
    "investigation": {
        "judge": "进入调查，请双方出示材料并核对证人所知范围。",
        "prosecutor": "请证人指出材料中可以直接核对的记载。",
        "defender": "请区分材料原文与当事人的推断。",
        "witness": "我只能指认所示材料的记载，其他情况无法确认。",
    },
    "debate": {
        "judge": "请就同一争点分别回应。",
        "prosecutor": "控方主张结合材料核对关键行为与结果。",
        "defender": "辩方认为仍需审查其他合理解释。",
    },
    "closing": {
        "prosecutor": "控方保留上述主张。",
        "defender": "辩方保留上述异议。",
        "judge": "本轮训练结束，未决争点保留供复盘。",
    },
}
