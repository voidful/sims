# 世界記憶、時序演化與事後訪談

目錄：什麼時候用｜長文本全域抽樣｜建世界與多輪匯入｜注入變數與社群傳播｜用檢索工具寫報告｜事後追問與批量問卷｜報告前屏障與防捏造稽核｜匯出離線探索器

這份指南對應內建的 `scripts/world.py`（只用 Python 3 標準函式庫，不需外部資料庫或金鑰）。快檢跑完就走時不必用；**標準以上、多輪改版重測、跨渠道對照、有社群／口碑互動的產品，或需要留存可查稽核紀錄時**用這套工具。

## 什麼時候用

- **種子資料很大**（數千則評論、客服信、訪談逐字稿）：用 `world.py sample` 跨全文等距抽樣，避免只看前幾百行。
- **多輪修正與重測**：用 `world.py ingest` + `inject` + `panorama` 追蹤每個問題的時序變化——自動標出**假修復**（改版說修了但還在）、**新弄壞的**、**復發**、**確認修好（歷史）**與**未確認是否重測**。
- **跨渠道／多角色／社群傳播**：同一批角色分別在手機與桌機、或 A/B 版本、或「顧客下單 → 店家處理 → 公開評論影響下一位顧客」的場景操作時，用 `--channel`、`--actor` 與 `inject --kind social` 串起關係。
- **想問「為什麼在這裡放棄」**：用 `world.py interview-brief` 依該角色自己的操作紀錄產出隔離的追問提示詞，收回寫成 `interviews.jsonl`。
- **報告怕寫錯或漏掉**：寫完前先過 `world.py barrier`（確認全部跑完、瀏覽器都關了、標準沒改），寫完後跑 `world.py audit`（檢查引用的角色、問題編號、截圖路徑與用語誠實度）。

## 長文本全域抽樣

評論、客服信或規格書超過幾萬字時，不要只讀開頭。用 `sample` 切塊後從頭、中、尾等距抽樣，單塊太長也保留首尾：

```bash
python3 "<skill>/scripts/world.py" sample reviews.txt support-tickets.md --max-chars 24000 --chunks 20 -o sims/seed.md
```

產出的 `sims/seed.md` 會保留檔名、區塊編號與字元範圍，拿來整理人物卡與需求權重時可直接附來源。

## 建世界與多輪匯入

`browse.js` 每次操作都會在截圖資料夾同時寫入 `actions.log` 與結構化的 `events.jsonl`（含輪次、渠道、網址、網頁錯誤、擋下送出、截圖路徑、耐心剩餘）。開瀏覽器時加上 `--round` 和 `--channel`：

```bash
node "<skill>/scripts/browse.js" open U001 http://localhost:3000 --device phone-small --round 1 --channel mobile --shots sims/shots/r1/U001
node "<skill>/scripts/browse.js" status   # 確認目前還開著哪些瀏覽器、走了幾步
```

收工後建立並匯入 `sims/world.json`：

```bash
python3 "<skill>/scripts/world.py" init sims/world.json --product "山腳下露營" --goal "檢查訂位體驗"
python3 "<skill>/scripts/world.py" ingest sims/world.json \
  --panel sims/panel.json \
  --events sims/shots/r1 \
  --results sims/results-r1.jsonl \
  --findings sims/findings-r1.jsonl \
  --rubric sims/rubric.json \
  --actor "ORG-01:organization:營主後台:負責接單、改單與退款" \
  --round 1 --channel mobile --status completed
```

- `--events` 可直接傳資料夾，腳本會遞迴收集底下所有 `events.jsonl`。
- 重複執行 `ingest` 會自動去重，不會把同一筆事件算兩次。
- `--actor` 用來補進「顧客的顧客」或機構角色（例如營主、客服、審核團隊、競品官方帳號），和個別模擬使用者分開標成 `organization`。

## 注入變數與社群傳播

改版、調價、斷線、或某位使用者留了負評／分享連結影響下一批人時，用 `inject` 記在對應的輪次裡：

```bash
# 改版重測：把 CHANGELOG 宣稱修好的編號記在 --claims-fixed
python3 "<skill>/scripts/world.py" inject sims/world.json \
  --round 2 --kind revision \
  --summary "v2：調整送出鈕位置、修正連點重複送出" \
  --claims-fixed S-01,S-02

# 社群／口碑傳播：U001 公開抱怨隱藏費用，影響後續的 U004、U005
python3 "<skill>/scripts/world.py" inject sims/world.json \
  --round 2 --kind social --channel community \
  --source-actor U001 --affects U004,U005 \
  --summary "U001 在社群發文抱怨送出後才多收 NT$320"
```

第二輪跑完後匯入新結果，把**真的重測且確認修好**的標在 `--resolved`，沒重跑的標在 `--untested`（沒重跑不要猜）：

```bash
python3 "<skill>/scripts/world.py" ingest sims/world.json \
  --events sims/shots/r2 --findings sims/findings-r2.jsonl \
  --resolved S-01 --untested S-09 --round 2 --channel mobile --status completed
```

如果 `S-02` 在 `--claims-fixed` 裡、第二輪又在 `findings-r2.jsonl` 出現，`panorama` 會直接標成**沒修好（說修了但還在）**。如果原本已標 `--resolved` 的問題在第三輪又出現，會標成**復發**。

## 用檢索工具寫報告

人數多或跑了多輪時，不要靠記憶彙整，先用檢索工具查清楚再下筆：

```bash
python3 "<skill>/scripts/world.py" panorama sims/world.json             # 現行／假修復／新出現／復發／歷史／跨渠道全景
python3 "<skill>/scripts/world.py" trace sims/world.json S-01           # 單一問題的完整因果鏈、受影響角色、操作紀錄與截圖
python3 "<skill>/scripts/world.py" search sims/world.json "Cookie"      # 關鍵字檢索事實、實體、操作事件與訪談
python3 "<skill>/scripts/world.py" timeline sims/world.json             # 逐輪活動、錯誤與問題總表
python3 "<skill>/scripts/world.py" stats sims/world.json                # 逐角色與渠道統計
```

## 事後追問與批量問卷

發現多人卡住或放棄，想知道「當下怎麼理解這個畫面」時，可以事後追問同一批模擬使用者，或對特定群組發同一份問卷：

```bash
python3 "<skill>/scripts/world.py" interview-brief sims/world.json \
  --filter failed \
  --question "你在哪一步決定停下來？當時以為按下那個按鈕會發生什麼？" \
  --question "如果一定要完成這件事，你接下來會怎麼做？" \
  -o sims/interview-brief.md
```

- 每位角色的提示詞只會帶入**他自己的人物設定、他自己剛才的操作紀錄**，以及明確指向他的外部事件；絕不透漏原始碼或其他人的私密操作。
- 把收回的回答存成 `sims/interviews.jsonl`（每行 `{"person":"U001","round":1,"question":"...","answer":"...","quotes":["..."]}`），再用 `world.py ingest sims/world.json --interviews sims/interviews.jsonl` 匯入。
- 匯入時會自動清掉誤包的工具呼叫 JSON 或捏造的 `<tool_result>` 標籤，並把證據等級固定標為 `interview`。
- **嚴格區分行為與口述**：`interview` 只用來解釋「模擬角色為何那樣操作」，永遠不能推翻 `operated` 的完成／失敗結果，也不能寫成真人的想法。

## 報告前屏障與防捏造稽核

寫正式報告前跑一次屏障檢查，確認模擬已結束、瀏覽器都關了、名單沒有缺測、鎖定檔沒有被動過：

```bash
python3 "<skill>/scripts/world.py" barrier sims/world.json --rubric sims/rubric.json --panel sims/panel.json
```

報告寫完後跑稽核，檢查有沒有引用不存在的角色／問題編號、失效的截圖連結、外洩的 `<tool_result>` 標籤、漏寫的未解問題，或違反「說話要準」的過度宣稱：

```bash
python3 "<skill>/scripts/world.py" audit sims/world.json sims/report-2026-12-27.md --strict
```

## 匯出離線探索器

使用者想把結果給同事看、或想互動篩選時間線、實體關聯圖與人物訪談時，可匯出單檔離線 HTML（無外部 CDN、不連網）：

```bash
python3 "<skill>/scripts/world.py" export-html sims/world.json --report sims/report-2026-12-27.md -o sims/explorer.html
```
