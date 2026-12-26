# Sims

讓 Claude 找一群彼此差很多的模擬使用者，真的去操作你的產品，也用同一件事對照競品，最後交給你一份有截圖、能重現的問題清單。你要的話，它會接著修，再換一批人重測。

適用網頁、iOS、macOS、命令列工具、遊戲、AI 產品和文件。

## 安裝

```bash
git clone https://github.com/voidful/sims.git ~/.claude/skills/sims
```

開一個新的 Claude Code 對話就能用。腳本只需要 Python 3，不用另外裝套件。

## 直接說你要什麼

| 你說 | 它做 |
| --- | --- |
| 「看看這個網站體驗如何」 | 快檢：5 位模擬使用者，只給報告 |
| 「用不同使用者檢驗品質，對比競品」 | 標準：8 位，加 2–4 款競品，只給報告 |
| 「模擬 200 種使用者，都要比競品滿意，幫我改善」 | 完整：再加 200 人的自動化測試、修正、換人重測 |
| 「日本和沙烏地的人用起來會怎樣」 | 換語言、輸入法、名字、付款方式實際走一次 |

它不會自己上架、推送或公開發文。人數越多，用掉的額度越多，開始前會先告訴你規模。

## 你會拿到

- `sims/report-日期.md`：結論、最該修的三件事、每個問題的重現步驟和截圖、輸給競品的地方、沒測到的地方。
- `sims/personas.md` 和 `sims/panel.json`：同一批人，改版後可以直接重測。

## 這不是真人測試

模擬使用者擅長找出「做不到、看不懂、會壞掉」，不擅長預測真人喜不喜歡。所以：

- 每個問題都要有實際操作的證據，不收「我覺得很好用」。
- 評分標準在開跑前鎖定，之後改過就拒絕計分。
- 沒有實際操作過的競品，結論只寫「推估」。
- 分數不能拿來宣傳。

研究依據和參考過的同類專案見 [references/sources.md](references/sources.md)。

## 自己跑腳本

```bash
python3 scripts/make_panel.py assets/panel.example.json -o panel.json --deep 8   # 抽 200 人
python3 scripts/score.py freeze rubric.json                                      # 鎖定標準
python3 scripts/score.py run rubric.json panel.json results.jsonl --ours 新版      # 計分，和競品比勝負
python3 -m unittest discover -s tests                                            # 測試腳本
```

## English

Sims is an Agent Skill that sends a panel of simulated users through your product, runs the same tasks on competitors, and returns reproducible findings with screenshots. Ask in any language; it replies in yours. The instructions are written in Traditional Chinese. It finds what breaks or confuses, and it does not replace testing with real people.

## 授權

[MIT](LICENSE)
