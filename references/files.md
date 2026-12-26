# 檔案格式

目錄：單獨使用腳本｜`sims/` 裡有什麼｜名單設定 `panel.config.json`｜評分標準 `rubric.json`｜測試結果 `results.jsonl`｜怎麼判定勝負

自己寫檔、改設定或看不懂輸出時才讀。三個檔都是 JSON：不能有註解，最後一項後面不能有逗號。

## 單獨使用腳本

`browse.js` 要 Node 18 以上和 Chrome，其他要 Python 3，都不用裝套件。

```bash
node scripts/browse.js open U1 http://localhost:3000 --only keyboard   # 開一個只能用鍵盤的瀏覽器
node scripts/browse.js U1 key Tab key Enter
node scripts/browse.js close U1

python3 scripts/make_panel.py assets/panel.example.json -o panel.json --deep 8    # 抽 200 人，其中 8 位深訪
python3 scripts/score.py freeze assets/rubric.default.json panel.json             # 鎖定標準和名單
python3 scripts/score.py run assets/rubric.default.json panel.json results.jsonl --ours 新版
python3 -m unittest discover -s tests                                             # 測試；沒有 Chrome 會跳過瀏覽器那組
```

加 `--help` 看全部選項。

## `sims/` 裡有什麼

| 檔案 | 什麼時候有 | 用途 |
| --- | --- | --- |
| `report-日期.md` | 每次 | 報告。同一天第二份加 `-2` |
| `personas.md` | 每次 | 人物，下次沿用 |
| `shots/日期/` | 每次 | 報告用到的截圖 |
| `scripts/` | 每次 | 重現問題的腳本，改版後直接重跑。可以用 `browse.js` 的指令串成一支 shell 檔；用 `tapon 確認訂位` 而不是座標，版面改了也還能跑 |
| `panel.config.json`、`panel.json` | 完整規模 | 抽人的設定和名單 |
| `rubric.json`、`rubric.json.lock` | 完整規模 | 評分標準和鎖定紀錄 |
| `results.jsonl` | 完整規模 | 每人每款產品一筆結果 |

瀏覽器設定檔、下載檔、錄影這些大檔放系統暫存區，不放這裡。不要替使用者 commit；要不要進版本控制由他決定。

## 名單設定 `panel.config.json`

從 `assets/panel.example.json` 複製再改。

| 欄位 | 意思 |
| --- | --- |
| `product` | 產品名稱，只用來顯示 |
| `size`、`seed` | 人數；換 `seed` 就換一批人。選項的順序也會影響抽到誰，之後別重排 |
| `axes` | 每個軸底下是 `選項: 權重`。權重 3 的人數大約是權重 1 的三倍，每個選項至少一人 |
| `axes.device`、`axes.appearance` | 這兩個名字有特別作用：重測時 `--lap` 會換設備，第 2 輪起偶數輪會深淺對調 |
| `device_groups` | 可以互換的設備放同一組，例如手機一組、桌機一組。不寫就全部可以互換 |
| `goals` | 使用者要做的事。`say` 是他會說的話，`done_when` 是完成條件（不告訴他），`weight` 是多少人做這件事 |
| `goals.budget` | 預期幾步內做完，超過會扣分。這是你自己的估計，報告要講明 |
| `goals.only_if` | 只有這些人會做，例如 `{"device": ["手錶"]}` |
| `goals.keep_device` | `true` 表示重測時不換設備 |
| `exclude` | 不可能的組合。同一條裡的條件同時成立才排除 |
| `needs` | `需求: 權重`，權重用評論裡被提到的次數；沒有評論就自己估，並寫明是假設 |
| `needs_per_person` | 每人在意幾項，第一項是他最在意的 |

軸或選項的名字打錯，腳本會停下來告訴你。

## 評分標準 `rubric.json`

從 `assets/rubric.default.json` 複製，開跑前和名單一起鎖定。數字都是設計決定，不是研究結論。

| 欄位 | 預設 | 意思 |
| --- | --- | --- |
| `needs_share` | 0.6 | 「在意的事有沒有做到」佔總分幾成，其餘看過程順不順 |
| `top_need_weight` | 2 | 最在意那一項的比重是其他的幾倍 |
| `flag_cost` | 0.1–0.2 | 過程中每遇到一次阻礙扣多少。可以加自己的種類 |
| `extra_step_cost` | 0.05 | 每多走一步扣多少 |
| `process_floor` | 0.4 | 只要做完，過程分最低給多少 |
| `very_satisfied`、`satisfied`、`neutral` | 90、75、50 | 三個等級的門檻 |
| `tie` | 1 | 兩款差在幾分以內算平手 |

**沒做完就是 0 分、不滿意。** 要到「非常滿意」，除了分數夠，最在意的那項要完全做到，其他項也不能是 0。

## 測試結果 `results.jsonl`

一行一筆，一位使用者用一款產品。

```json
{"product": "新版", "person": "U001", "done": true, "steps": 5, "needs": {"不閃退": 1, "能搜尋": 0.5}, "flags": ["small_target"], "evidence": "operated", "note": ""}
{"product": "打電話訂", "person": "U001", "done": true, "steps": null, "needs": {"不閃退": 1, "能搜尋": 0}, "evidence": "estimated"}
```

| 欄位 | 必填 | 怎麼填 |
| --- | --- | --- |
| `product`、`person` | 是 | 產品名稱；名單裡的編號 |
| `done` | 是 | `true` 或 `false`。照完成條件判斷，不是他自己覺得 |
| `evidence` | 是 | `operated` 真的操作過；`public` 只看公開資料；`estimated` 自己推估。不確定就選比較弱的 |
| `needs` | 建議 | 這個人在意的每一項：做到 1、做到一半 0.5、沒做到 0。沒寫的算沒做到 |
| `steps` | 否 | 走了幾步。沒辦法數就填 `null`，不扣分 |
| `flags` | 否 | 遇到的阻礙，只能用 `rubric.json` 的 `flag_cost` 裡有的名字 |
| `note` | 否 | 沒做完時寫卡在哪裡，會出現在報告 |

## 怎麼判定勝負

同一位使用者兩款都用過才比。先比有沒有做完，都做完才比分數。

- 分出高下的人不到 10 位：**樣本不足**。超過一半平手：**多半平手**。
- 勝率 95% 區間整段在 50% 以上：**勝出**；整段在 50% 以下：**落後**；跨過 50%：**分不出勝負**。
- 分數較高但做完的人比較少：**不算勝出**。
- 任何一方不是全部實際操作過：判定前面加「推估」。

「勝出」只代表這批模擬使用者、這幾件事、這把尺。看表格下面那句「比較強的／比較弱的」，那才是能拿來改產品的資訊。
