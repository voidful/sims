# 在本機追查少掉的姓氏

這個練習用 Python 3.9 以上的標準函式庫。沒有網路請求，也不需要模型或瀏覽器。在 Sims 儲存庫根目錄執行以下命令，輸出請用新的資料夾。

```sh
python3 examples/cli/run.py --out "sims/cli-first"
python3 examples/cli/run.py --verify "sims/cli-first"
```

[示範工具](surname.py) 故意把姓氏截成一個字。預期看到 **2/8** 完成，另外六筆即使程式正常結束，仍未完成任務。這八筆為固定腳本案例，角色設定和一步完成的預算都是示範假設，不能用來估計真人成功率或滿意度。

## 從結果查回輸入

1. [panel.config.json](panel.config.json) 設定同一件事「保留完整姓氏」。每個姓氏都測一次命令列參數及一次標準輸入，涵蓋逐筆登記與批次匯入兩種情境。
2. 開啟 `sims/cli-first/report.md`，找一個標了 `S-01` 的編號。用同一個 `person` 在 `findings.jsonl` 找問題，在 `results.jsonl` 查完成條件和 `evidence: scripted`，再到 `trace.jsonl` 對照 `argv`、`stdin`、`expected`、`stdout`、`stderr` 與 `exit`。`panel.json` 的 `id` 就是這個編號。
3. 例如下面兩次操作都應保留傳入的姓氏，實際上分別只印出「歐」和「D」。`S-01` 指輸出和預期不符。若工具執行失敗則記成 `S-02`。

```sh
python3 examples/cli/surname.py --surname 歐陽
printf '%s\n' 'De la Cruz' | python3 examples/cli/surname.py
```

## 重跑與判讀

`run.py` 用 `make_panel.py` 抽人，複製評分標準，先呼叫 `score.py freeze`，再逐筆執行程式並用 `score.py run` 產生報告。同一個目錄不能重建。想只重算原來的成績，可以執行下面的命令。

```sh
python3 scripts/score.py run sims/cli-first/rubric.json sims/cli-first/panel.json sims/cli-first/results.jsonl --ours surname
```

`--verify` 用目前版本的範例和設定重跑，逐行核對三份紀錄和重新計算的報告。它不執行紀錄裡的任意指令，也不改寫證據。改過範例後，請用不同的 `--out` 路徑另存結果，保留舊版的 commit 和原有檔案。這個檢查用來發現不一致，無法證明紀錄出處。

換成自己的工具前，先在副本改任務、輸入和完成條件。練習只使用假資料。真實專案請勿把金鑰、聯絡資料或未遮蔽的輸出存進紀錄。

## English quick reference

From the repository root, run the two Python commands above with a new output folder. The toy program deliberately truncates surnames. Four fictitious inputs each take two paths, an argument and standard input. Only two of eight cases preserve the name. Match each `person` to its `id` in `panel.json`. Compare the expected value and stdout in `trace.jsonl` with the outcome and issue ID in `results.jsonl` and `findings.jsonl`. All eight cases are scripted. The verification command replays the bundled example and checks the saved evidence and report without overwriting them. Keep sensitive inputs and outputs out of logs.
