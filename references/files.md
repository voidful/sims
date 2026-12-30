# 檔案格式

目錄：單獨使用腳本｜`sims/` 裡有什麼｜名單設定 `panel.config.json`｜評分標準 `rubric.json`｜測試結果 `results.jsonl`｜找到的問題 `findings.jsonl`｜怎麼判定勝負

自己寫檔、改設定或看不懂輸出時才讀。三個檔都是 JSON：不能有註解，最後一項後面不能有逗號。

## 單獨使用腳本

想走完一次可核對的流程，先跑[離線 CLI 練習](../examples/cli/README.md)。`python3 examples/cli/run.py --out sims/cli-first` 會從設定產生名單，鎖定後執行，並在新資料夾寫入三份 JSONL 和報告。接著用 `python3 examples/cli/run.py --verify sims/cli-first` 核對。以下是各腳本的獨立用法。

`browse.js` 要 Node 18 以上和 Chrome，其他要 Python 3，都不用裝套件。

```bash
node scripts/browse.js open U1 http://localhost:3000 --only keyboard --round 1 --channel web  # 開受限瀏覽器並寫入 events.jsonl
node scripts/browse.js U1 key Tab key Enter
node scripts/browse.js status                                                                 # 查看還開著的瀏覽器與步數
node scripts/browse.js close U1

python3 scripts/make_panel.py assets/panel.example.json -o panel.json --deep 12 --cards personas.md  # 抽人並輸出人物卡草稿
python3 scripts/howmany.py compare                                                                    # 比輸贏要幾位
python3 scripts/score.py freeze assets/rubric.default.json panel.json                                 # 鎖定標準和名單
python3 scripts/score.py run assets/rubric.default.json panel.json results.jsonl --ours 新版 --sensitivity
python3 scripts/world.py init sims/world.json --product 新版                                           # 建本地時序世界記憶
python3 scripts/world.py ingest sims/world.json --panel panel.json --events sims/shots --findings findings.jsonl --round 1 --status completed
python3 scripts/world.py panorama sims/world.json                                                     # 現行／假修復／歷史全景
python3 scripts/world.py audit sims/world.json sims/report-2026-12-27.md                              # 防捏造與證據接地稽核
python3 -m unittest discover -s tests                                                                 # 測試；沒有 Chrome 會跳過瀏覽器那組
```

加 `--help` 看全部選項。`world.py` 的完整流程見 [references/swarm.md](swarm.md)。

## `sims/` 裡有什麼

| 檔案 | 什麼時候有 | 用途 |
| --- | --- | --- |
| `report-日期.md` | 每次 | 報告。同一天第二份加 `-2` |
| `personas.md` | 每次 | 人物，下次沿用 |
| `shots/日期/` | 每次 | 報告用到的截圖，以及 `browse.js` 寫出的 `actions.log` 與結構化 `events.jsonl` |
| `scripts/` | 每次 | 重現問題的腳本，改版後直接重跑。可以用 `browse.js` 的指令串成一支 shell 檔；用 `tapon 確認訂位` 而不是座標，版面改了也還能跑 |
| `findings.jsonl` | 標準以上 | 每人找到哪些問題，用來判斷還要不要加人 |
| `world.json` | 標準以上、多輪重測 | 本地時序世界記憶：實體、關聯、操作事件、注入變數、跨輪問題演化與事後訪談 |
| `interviews.jsonl` | 有事後追問時 | 模擬角色依自身操作紀錄回答的事後訪談／批量問卷（證據標記 `interview`） |
| `panel.config.json`、`panel.json` | 完整、比輸贏 | 抽人的設定和名單 |
| `rubric.json`、`rubric.json.lock` | 完整、比輸贏 | 評分標準和鎖定紀錄 |
| `results.jsonl` | 完整、比輸贏 | 每人每款產品一筆結果 |
| `explorer.html` | 需要互動檢視時 | `world.py export-html` 匯出的單檔離線互動探索器 |

瀏覽器設定檔、下載檔、錄影這些大檔放系統暫存區，不放這裡。不要替使用者 commit；要不要進版本控制由他決定。

## 名單設定 `panel.config.json`

從 `assets/panel.example.json` 複製再改。

| 欄位 | 意思 |
| --- | --- |
| `product` | 產品名稱，只用來顯示 |
| `size` | 不寫就自動算：抽到任兩個條件的搭配都出現過，這時不看權重，只排除權重 0 的。寫了就照這個人數、依權重分配 |
| `seed` | 換號碼就換一批人。選項的順序也會影響抽到誰，之後別重排 |
| `axes` | 每個軸底下是 `選項: 權重`。有寫人數時，權重 3 的人數大約是權重 1 的三倍，每個選項至少一人 |
| `axes.device`、`axes.appearance` | 這兩個名字有特別作用：重測時 `--lap` 會換設備，第 2 輪起偶數輪會深淺對調 |
| `device_groups` | 可以互換的設備放同一組，例如手機一組、桌機一組。不寫就全部可以互換 |
| `goals` | 任務物件的陣列，每項要有唯一的 `id` 和 `say`。`say` 是他會說的話，`done_when` 是完成條件（不告訴他），`weight` 是多少人做這件事 |
| `goals.budget` | 預期幾步內做完，超過會扣分。這是你自己的估計，報告要講明 |
| `goals.only_if` | 只有這些人會做，例如 `{"device": ["手錶"]}` |
| `goals.keep_device` | `true` 表示重測時不換設備 |
| `exclude` | 不可能的組合。同一條裡的條件同時成立才排除 |
| `needs` | `需求: 權重`，權重用評論裡被提到的次數；沒有評論就自己估，並寫明是假設 |
| `needs_per_person` | 每人在意幾項，第一項是他最在意的 |
| `actors` | 可選。機構或利害關係人角色陣列（如店家、客服、收件者）：`[{"id": "ORG-01", "kind": "organization", "name": "...", "role": "...", "summary": "..."}]` |

軸或選項的名字打錯，腳本會停下來告訴你。

## 評分標準 `rubric.json`

從 `assets/rubric.default.json` 複製，開跑前和名單一起鎖定。數字都是設計決定，不是研究結論。

| 欄位 | 預設 | 意思 |
| --- | --- | --- |
| `needs_share` | 0.6 | 「在意的事有沒有做到」佔總分幾成，其餘看過程順不順 |
| `top_need_weight` | 2 | 最在意那一項的比重是其他的幾倍 |
| `flag_cost` | 0.1–0.2 | 過程中每遇到一次阻礙扣多少。`other` 必填，例如 `{"other": 0.1}`。可以加自己的種類 |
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
| `evidence` | 是 | `operated` 獨立的代理真的操作過；`scripted` 固定腳本跑的；`public` 只看公開資料；`estimated` 自己推估。不確定就選比較弱的 |
| `needs` | 建議 | 這個人在意的每一項：做到 1、做到一半 0.5、沒做到 0。沒寫的算沒做到 |
| `steps` | 否 | 走了幾步，填非負整數。沒辦法數就填 `null`，不扣分 |
| `flags` | 否 | 遇到的阻礙，只能用 `rubric.json` 的 `flag_cost` 裡有的名字 |
| `note` | 否 | 沒做完時寫卡在哪裡，會出現在報告 |

## 找到的問題 `findings.jsonl`

一行一位，照上場順序。同一個問題一定要用同一個名字，不然會一直算成新的；沒找到就寫 `[]`。人物編號和問題名稱都要填非空白字串。差很多的使用者各用一個檔。

```json
{"person": "U1", "found": ["送出鍵被蓋住", "手機提示是美國格式"]}
```

## 怎麼判定勝負

每款有缺測時先列出前 20 個待補編號。未回報的資料無法判斷結果，與有回報但沒完成任務的 `done: false` 分開計算。表頭的完成率只算各款已回報的資料，配對表只算雙方都有回報的交集。資料不齊時，先列出配對筆數，暫不顯示勝率或判定趨勢。

同一位使用者兩款都用過才比。先比有沒有做完，都做完才比分數。平手的人不算，只看分出高下的人裡，我們贏的比例是不是高到不像碰巧（精確的雙尾符號檢定，和 McNemar 精確檢定同一種算法）。一次比好幾款會用 Holm 法校正。

| 判定 | 意思 |
| --- | --- |
| 顯著勝出、顯著落後 | p < 0.05。後面若寫「但 14/20 人沒差別」，表示差距是真的，但多數人感覺不到 |
| 沒有顯著差異 | 這個人數測不出來，不代表一樣好 |
| 多半平手 | 超過一半的人沒差別，也不顯著 |
| 樣本不足 | 分出高下的人太少，全贏也不會顯著。只和一款比時，至少要 6 位分出高下 |
| 不算勝出 | 分數顯著較高，但做完的人比較少 |
| 還沒測完，先不判 | 名單上有人還沒兩款都用過。中途偷看、看到贏就停，會把碰巧當成真的 |
| 看起來較好、看起來較差 | 有一方只看公開資料、是推估，或是固定腳本跑的，不做檢定 |

腳本不做檢定，因為同一支腳本再跑一百次也是同一個結果，不是一百份證據。

「顯著勝出」只代表這批模擬使用者、這幾件事、這把尺。看表格下面那句「比較強的／比較弱的」，那才是能拿來改產品的資訊。
