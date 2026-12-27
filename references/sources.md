# 根據

2026-12-26 查閱。方法有爭議或使用者問「這樣準嗎」時再讀。

## 模擬使用者能信到哪裡
- NN/g，Synthetic Users: If, When, and How to Use AI-Generated "Research"：適合準備和找題目，不能取代真人。https://www.nngroup.com/articles/synthetic-users/
- NN/g，Synthetic Users vs. Human Respondents（2026-10）：120 位模擬受訪者的答案集中在十來種說法，604 位真人超過 50 種。https://www.nngroup.com/articles/synthetic-users-vs-human-respondents/
- NN/g，Evaluating AI-Simulated Behavior（2025-08）：抓得到趨勢，抓不到幅度與差異；餵真人訪談比只給人物描述準。https://www.nngroup.com/articles/ai-simulations-studies/
- Kuric 等，What Would GPT Click（arXiv 2605.18302）：12 組首次點擊測試、3,431 筆真人資料，53% 的任務分布和真人顯著不同；加人物設定或思考鏈沒有明顯改善。https://arxiv.org/abs/2605.18302
- UXAgent（arXiv 2504.09407）：用大量代理預演易用性測試，定位是真人測試前的試跑。https://arxiv.org/abs/2504.09407

## 要幾個人

找問題：
- Guest、Namey、Chen 2020，PLOS ONE：前 4 位當底，看最近 2 位帶來的新主題是不是 ≤5%，所以最早第 6 位才能停。背景相近的人，6–7 位聽到大部分主題，11–12 位更穩。`howmany.py enough` 用的就是這條規則。https://doi.org/10.1371/journal.pone.0232076
- Hennink、Kaiser 2022，Social Science & Medicine：整理 23 篇研究，背景相近、題目窄時 9–17 次訪談飽和；跨國或要深入理解意義時需要更多。https://pubmed.ncbi.nlm.nih.gov/34785096/
- Hennink、Kaiser、Marconi 2017：9 次訪談聽到所有主題的範圍，16–24 次才理解為什麼。https://pubmed.ncbi.nlm.nih.gov/27670770/
- Hagaman、Wutich：132 位、四個地點；每個地點 16 次以內找得到當地的主題，跨文化的共同主題要 20–40 次。https://asu.elsevierpure.com/en/publications/how-many-interviews-are-enough-to-identify-metathemes-in-multisit
- Faulkner 2003：60 位真人做易用性測試，隨機抽 5 位找到 55%–99% 的問題，抽 10 位最差也有 80%，20 位最差 95%。https://pubmed.ncbi.nlm.nih.gov/14587545/
- NN/g：差很多的使用者分組測，兩組時每組 3–4 位，三組以上每組 3 位。https://www.nngroup.com/articles/why-you-only-need-to-test-with-5-users/

走遍各種情況：
- Kuhn、Wallace、Gallo 2004，IEEE TSE：軟體故障多半由少數幾個條件湊在一起造成。我們只保證「任兩個條件」都碰過，三個以上條件才會出的錯可能漏掉。https://csrc.nist.gov/pubs/journal/2004/06/software-fault-interactions-and-implications-for-s/final

比輸贏：
- 同一人用兩款是配對設計，只有分出高下的人提供證據；人少時用精確檢定。配對檢定需要的人數可參考 https://pmc.ncbi.nlm.nih.gov/articles/PMC3898531
- Simmons、Nelson、Simonsohn 2011，Psychological Science：蒐集和分析資料時太有彈性，會讓碰巧的結果變成「顯著」。所以人數先定、標準先鎖、全部測完才算。https://pubmed.ncbi.nlm.nih.gov/22006061/
- Hurlbert 1984：重複量同一個東西不算多一份獨立證據。固定腳本不做檢定就是這個原因；套到模擬使用者是我們自己的推論。https://en.wikipedia.org/wiki/Pseudoreplication
- NN/g：對真人下量化結論，一般情況約 40 位（95% 信心、誤差 ±15%）。https://www.nngroup.com/articles/summary-quant-sample-sizes/

模擬使用者加人的極限：
- UXCascade（arXiv 2601.15777）：32 個代理、17 個埋好的問題，9 個至少被一個代理找到，另外 8 個沒有任何代理找到。https://arxiv.org/abs/2601.15777
- Persona Collapse（arXiv 2604.24698）：八個模型扮的人都會擠在一起，多抽幾個人也沒有改善。https://arxiv.org/abs/2604.24698
- Huang、Wu、Wang（arXiv 2502.17773）：模擬人數要有上限。拿社會意見題測，最好的 GPT-4o 大約只抵 58 位真人；中學數學題，最好的模型約 22 位。都是舊模型。https://arxiv.org/abs/2502.17773
- 我們自己的資料：示範網站兩次快檢共 10 位模擬使用者、22 個埋好的瑕疵。平均 1 位找到 4.9 個、5 位 11.5 個、10 位 13 個。把這 10 位的順序打亂重算，上面那條停止規則平均在第 7.6 位停，已找到 13 個裡的 12.5 個。只有一個小網站，當作參考。

檢定力、信賴區間的算式和 SciPy 對過，檢定力另外用亂數模擬核對過。

## 評估方法
- 認知演練的四個問題：https://en.wikipedia.org/wiki/Cognitive_walkthrough
- NN/g，Severity Ratings：頻率、影響、是否持續。https://www.nngroup.com/articles/how-to-rate-the-severity-of-usability-problems/
- NN/g，Competitive Usability Evaluations：選 2–4 個競品做同樣的任務。https://www.nngroup.com/articles/competitive-usability-evaluations/
- GenderMag 五個面向：https://gendermag.org/foundations.php
- Microsoft Inclusive Design：永久、暫時、情境的能力光譜。https://inclusive.microsoft.design/articles/inclusive-101-guidebook

## 文化與在地化
- Evaluating Cultural Adaptability（COLM 2024，GPT-3.5、15 國）：寫明國家有幫助，改用母語提問會變差。模型較舊，當作提醒。https://arxiv.org/abs/2408.06929
- W3C，Personal names around the world：https://www.w3.org/International/questions/qa-personal-names
- W3C，Text size in translation（引用 IBM 的舊數據）：10 個字元以內的英文短字串翻譯後可能到 200–300%。https://www.w3.org/International/articles/article-text-size
- Chrome，IME-safe enter-to-submit：https://developer.chrome.com/docs/modern-web-guidance/guides/forms/ime-safe-enter-submit
- NN/g，International Usability Testing：https://www.nngroup.com/articles/international-usability-testing/

## 參考過的同類 skill 與取用的想法
只取想法，文字與程式都是重寫的。

| 專案 | 取用 |
| --- | --- |
| Taiizor/labrats | 完成條件不告訴受試者；人物的限制由工具執行；把測試造成的問題分開；先說成本；附一個有缺陷的示範站 |
| Kelonwai/claude-skills（testing-with-synthetic-users） | 每輪換角度；乾淨的一輪才算過；環境隔離；提早停就寫未過關 |
| FellipeVieira2/persona-test | 顧客的顧客；人物檔重複使用；發現的狀態跨輪追蹤 |
| ChristoKurian/Synthetic-User-Test | 腳本大群與代理深訪分層 |
| suprenvb/tasmanian-devil | 有假設地弄壞它；重現才算數；依使用者損失排序 |
| travisseh/synthetic-user-feedback | 有疑問時真的去查競品與評論 |
| takechanman1228/claude-persona | 每位獨立呼叫，彼此看不到 |
| 666ghj/MiroFish | 長文本全域等距抽樣、個人與機構角色區分、結構化動作事件流、時序世界記憶（現行 vs 歷史）、動態變數注入、事後帶記憶追問與批量問卷、報告前完整性屏障、多工具檢索與防捏造工具輸出清理 |
