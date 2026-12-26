# 如何追查露營快檢的證據

[原始報告](report-2026-12-26.md) 和[人物卡](personas.md) 保持當時的內容。這次快檢沒有保留逐人 JSONL。以下只連結有文件支持的部分。

| 問題 | 可追查的來源 | 已知範圍 |
| --- | --- | --- |
| [S-06](report-2026-12-26.md#s-06-複姓和外國名字訂不了--擋住--小) 的 Daniel | [U5 人物卡](personas.md) 與原報告末尾 U5 的三次失敗紀錄，對照[截圖左側](shots/2026-12-26/S-06-surname.png) | 送出時只剩 D，錯誤訊息重複三次。 |
| S-06 的歐陽 | [重現腳本](scripts/repro.sh) 的 `surname2` 和[截圖右側](shots/2026-12-26/S-06-surname.png) | 這是額外的輸入法重現，沒有可確認的人物編號。 |

新報告請在每個問題旁保留人物編號和具體步驟，將後續重現與第一次發現分開。想看從名單、實際指令到逐人紀錄的完整流程，請跑[離線命令列練習](../cli/README.md)。

The original report and persona cards are unchanged. The Daniel case maps to U5. The separate compound surname reproduction has no confirmed persona ID. No per-person JSONL was saved for the original quick check.
