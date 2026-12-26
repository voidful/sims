#!/bin/zsh
# 重現 2026-12-26 報告裡的問題。用法：zsh repro.sh <browse.js 路徑> <網址> <截圖資料夾>
# 座標以 1280×800 為準；版面改了要重抓座標。
set -u
B=$1; URL=$2; OUT=$3
# 送出鈕只露出 Cookie 條上緣約 10px，所以點 (1210,746)
FILL=(tap 1018 357 tap 250 369 type 01092027 tap 322 513 type 林 tap 322 593 type 小雨 tap 322 673 type 0912345678)
SUBMIT=(tap 1210 746)
run() { local id=$1; shift; echo "== $id"; node $B open $id $URL --device laptop --shots $OUT/$id; "$@"; node $B close $id; }

double_fast()  { node $B double_fast $FILL; node $B double_fast $SUBMIT $SUBMIT wait 4000; }            # 連點，間隔約 0.2 秒
double_slow()  { node $B double_slow $FILL; node $B double_slow $SUBMIT wait 850 $SUBMIT wait 4000; }   # 間隔約 1 秒
reload_after() { node $B reload_after $FILL; node $B reload_after $SUBMIT wait 3000; node $B reload_after reload wait 800 tap 304 40; }
reload_mid()   { node $B reload_mid $FILL; node $B reload_mid reload wait 800; }
back_mid()     { node $B back_mid $FILL; node $B back_mid back; }
paste_html()   { node $B paste_html $FILL; node $B paste_html scroll 600 tap 322 613 paste '<b>粗體</b><h1>大字</h1>'; node $B paste_html $SUBMIT wait 3000; }
minus()        { node $B minus $FILL; node $B minus tap 331 443 tap 331 443; node $B minus tap 281 443; node $B minus tap 281 443 tap 281 443 tap 281 443; node $B minus $SUBMIT wait 3000; }  # 加到 3、減到 2、再減到 -1、送出
full_site()    { node $B full_site tap 1018 540 tap 250 369 type 01092027 tap 322 513 type 林 tap 322 593 type 小雨 tap 322 673 type 0912345678; node $B full_site $SUBMIT wait 3000; }  # 紅點的星空高台
surname2()     { node $B surname2 tap 1018 357 tap 250 369 type 01092027 tap 322 513 ime ㄡㄧㄤˊ 歐陽 tap 322 593 type 娜娜; }
past_date()    { node $B past_date tap 1018 357 tap 250 369 type 01012020 tap 322 513 type 林 tap 322 593 type 小雨 tap 322 673 type 0912345678; node $B past_date $SUBMIT wait 3000; }
delete()       { node $B delete $FILL; node $B delete $SUBMIT wait 3000; node $B delete tap 304 335; }
search_enter() { node $B search_enter tap 500 265 type 湖 key Enter; }
search_ime()   { node $B search_ime tap 500 265 ime ㄏㄨˊ 湖; }   # 注音選字時按 Enter
phone_dash()   { node $B phone_dash tap 1018 357 tap 250 369 type 01092027 tap 322 513 type 林 tap 322 593 type 小雨 tap 322 673 type 0912-345-678; node $B phone_dash $SUBMIT wait 500; node $B phone_dash scroll 600; }
toast()        { node $B toast $FILL; node $B toast $SUBMIT wait 1300; }
english()      { node $B english tap 439 40; node $B english tap 439 40; node $B english tap 1018 357; }   # 按 EN，再按一次想切回中文
covered_375()  { local id=covered_375; node $B close $id; node $B open $id $URL --device phone-small --shots $OUT/$id; node $B $id tap 304 382 tap 62 395 type 01092027 tap 130 539 type 林; node $B $id scroll 900 tap 130 321 type 小雨 tap 130 401 type 0912345678; node $B $id tap 304 630 wait 3000; }   # 送出鈕在 Cookie 條正下方，點那個位置
for t in ${4:-double_fast double_slow reload_after reload_mid back_mid paste_html minus full_site surname2 past_date delete search_enter search_ime phone_dash toast english covered_375}; do for x in ${=t}; do run $x $x; done; done
