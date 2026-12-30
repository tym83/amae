> Основная версия этого документа — английская: [tutorial.md](tutorial.md).

# Учимся Amae

Этот учебник ведёт от программы, которая печатает одну строку, до оператора,
который присматривает за кластером Kubernetes. Каждую программу в нём
проверяют тесты: под каждой показано ровно то, что она печатает. Точные
правила, на которых стоит каждая глава, собраны в [справочнике](reference.ru.md).

Компилятор собирают один раз командой `make`, а потом программу компилируют
и запускают:

```
bin/tc program.amae
./program
```

Amae помнит каждую программу, которую когда-либо выполнял (см. [главу 22](#22-во-второй-раз)),
поэтому первый запуск программы может отличаться от последующих. Здесь
показан вывод первых запусков.

Даже без сборки [лабораторные](https://tym83.github.io/amae/lab.html) дают тот
же компилятор в браузере: шесть упражнений по главам с 1 по 8 и 17, от одной
души до писем, и в каждом проверяется, что сказала ваша программа.

- [1. Душа](#1-душа)
- [2. Две души](#2-две-души)
- [3. Наедине с собой](#3-наедине-с-собой)
- [4. Слишком много слов](#4-слишком-много-слов)
- [5. Доверие, обещания и узы](#5-доверие-обещания-и-узы)
- [6. Сердце и нож](#6-сердце-и-нож)
- [7. Уход](#7-уход)
- [8. Память выцветает](#8-память-выцветает)
- [9. Много душ](#9-много-душ)
- [10. Ритуалы](#10-ритуалы)
- [11. Тишина](#11-тишина)
- [12. Мир](#12-мир)
- [13. Списки и словари](#13-списки-и-словари)
- [14. Вопросы к миру](#14-вопросы-к-миру)
- [15. Перетерпеть боль](#15-перетерпеть-боль)
- [16. Изучить файл](#16-изучить-файл)
- [17. Чувства случаются](#17-чувства-случаются)
- [18. Вместе](#18-вместе)
- [19. Как любят](#19-как-любят)
- [20. Прежде чем души встретятся](#20-прежде-чем-души-встретятся)
- [21. Долгая любовь](#21-долгая-любовь)
- [22. Во второй раз](#22-во-второй-раз)
- [23. Оператор](#23-оператор)
- [24. Байты и то, что не должно выцветать](#24-байты-и-то-что-не-должно-выцветать)
- [25. Чужая память](#25-чужая-память)
- [26. Машина внутри машины](#26-машина-внутри-машины)
- [27. Ядро на двух процессорах](#27-ядро-на-двух-процессорах)
- [Куда двигаться дальше](#куда-двигаться-дальше)

## 1. Душа

```amae
written by "amae"

soul alice
    say "hello, world"
end
```

```output
hello, world
```

Программа состоит из душ. Душу записывают так: `soul <имя>`, затем по строке
на каждое её действие и в конце `end`. `say` печатает значение. Когда каждая
душа доходит до своего `end`, программа завершается с кодом выхода 0.

Программа начинается с того, что говорит, кто её написал. Компиляция — это
свидание: компилятор не переводит программу, которая на него не согласилась,
а `written by` и есть согласие программы. Компилятор помнит своих авторов, и
программы автора, с которым он ещё не знаком, читает внимательнее.

## 2. Две души

```amae
written by "amae"

soul alice
    meet bob
    tell bob "hello"
    hear bob into reply
    say "alice heard: " + reply
end

soul bob
    meet alice
    hear alice into greeting
    say "bob heard: " + greeting
    tell alice greeting + " to you"
end
```

```output
bob heard: hello
alice heard: hello to you
```

Души живут бок о бок и ничего не делят между собой. Передать другой душе
значение можно, только сказав его, а прежде двоим нужно встретиться.
`meet bob` ждёт, пока bob не встретит alice; `tell bob "hello"` ждёт, пока bob
не дойдёт до `hear alice into …`; после этого обе идут дальше вместе, а
значение оказывается в переменной bob.

Ожидание — сердце языка. Душа, которая говорит с тем, кто никогда не слушает,
будет ждать вечно; если во всём мире никто больше не может сдвинуться с места,
программа завершается с кодом выхода 2 и сообщает в стандартный поток ошибок,
кто кого ждал.

## 3. Наедине с собой

```amae
written by "amae"

soul counter
    let i = 1
    while i <= 15
        if i % 15 == 0
            say "FizzBuzz"
        else
            if i % 3 == 0
                say "Fizz"
            else
                if i % 5 == 0
                    say "Buzz"
                else
                    say i
                end
            end
        end
        i = i + 1
    end
end
```

```output
1
2
Fizz
4
Buzz
Fizz
7
8
Fizz
Buzz
11
Fizz
13
14
FizzBuzz
```

Внутри души Amae — обычный маленький язык: переменные (`let i = 1`, а
потом `i = i + 1`), числа и строки (списки и словари — в [главе 13](#13-списки-и-словари)), `if … else … end` и `while … end`.
`+` склеивает строки, а число, приклеенное к строке, становится текстом.
Логического типа нет: сравнение даёт `1` или `0`, и с ними работают `and`,
`or` и `not`.

## 4. Слишком много слов

```amae
written by "amae"

soul ben
    meet ana
    tell ana "I saw you and forgot my own name"
    tell ana "I will write you a song"
    tell ana "I already told my mother about you"
    tell ana "sorry, that was too much"
end

soul ana
    meet ben
    hear ben into a
    hear ben into b
    hear ben into c
    say "afraid of ben: " + afraid of ben
    say "passion for ben: " + passion ben
    hear ben into d
    say "later, ana hears: " + d
end
```

```output
afraid of ben: 1
passion for ben: 2
later, ana hears: sorry, that was too much
```

Ben говорит три фразы подряд, и ana не отвечает ни на одну. На третьей ana
начинает его бояться: какое-то время она его не слышит, а её страсть к нему
убывает на единицу. Ben не застрял, его лишь придержали: четвёртая фраза ждёт,
пока страх у ana не пройдёт, и она слышит её позже.

Всё дело в ответах. Каждое слово, которое одна душа говорит другой, ничего не
услышав в ответ, усиливает давление; когда оно превышает близость слушающего с
говорящим больше чем на два, слушающий пугается. Между незнакомцами это
случается на третьем слове. Ответ снимает давление и копит ту близость, благодаря
которой следующий разговор может быть длиннее.

## 5. Доверие, обещания и узы

```amae
written by "amae"

soul alice
    meet bob
    let n = 0
    while n < 3
        tell bob "how was your day?"
        hear bob into answer
        warm to bob
        n = n + 1
    end
    promise bob
    promise bob
    promise bob
    say "alice trusts bob " + trust bob + " times over"
    say "alice feels " + bond with bob
end

soul bob
    meet alice
    let n = 0
    while n < 3
        hear alice into question
        tell alice "long, but better now"
        n = n + 1
    end
    say "bob feels " + bond with alice
end
```

```output
bob feels romantic love
alice trusts bob 3 times over
alice feels consummate love
```

Каждая душа хранит собственный взгляд на всякую душу, с которой встречалась,
и два взгляда на одни и те же отношения не совпадают. Складываются они из
четырёх величин:

- **страсть**: три с первого взгляда (когда две души встречаются впервые и
  пришли на встречу в один и тот же миг), по одной за каждую следующую встречу;
  в разлуке страсть остывает;
- **близость**: по одной с обеих сторон за каждый ответ;
- **обязательство**: по одному за каждое `promise`;
- **доверие**: его душа отсчитывает сама, через `warm to` и `cool to`.

`bond with` называет отношения по треугольнику любви Стернберга — смотря по
тому, какие из трёх величин, близость, страсть и обязательство, дошли до трёх.
Bob ответил трижды и ничего не обещал: это романтическая любовь
(`romantic love`). Alice к тому же дала обещания: совершенная любовь
(`consummate love`).

## 6. Сердце и нож

```amae
written by "amae"

soul alice
    meet bob
    meet carol
    give heart to carol
    hear carol into reply
    say "alice hears carol: " + reply
    say "alice's scar from carol: " + scar 1 of carol
    say "alice's scar from bob: " + scar 1 of bob
    forgive bob
    hear bob into reply
    say "alice forgives bob and hears: " + reply
end

soul bob
    meet alice
    knowingly wound alice
    tell alice "I did not mean it"
end

soul carol
    meet alice
    wait
    wait
    knowingly wound alice
    tell alice "I am sorry"
end
```

```output
alice hears carol: I am sorry
alice's scar from carol: wounded by carol
alice's scar from bob: wounded by bob
alice forgives bob and hears: I did not mean it
```

`wound` ранит другую душу: её доверие к вам падает до нуля, близость
уменьшается вдвое, и у неё остаётся шрам с именем того, кто ранил. Если она
не отдавала вам сердца, она ещё и закрывается: не станет ни слушать вас, ни
встречаться с вами, пока не простит.

Alice отдала сердце carol, но не bob. Оба её ранят, и оба потом что-то
говорят. Carol она слышит сразу, а слова bob ждут, пока она его не простит.
Отданное сердце — вот что позволяет отношениям пережить рану. Без него не
обходится и `confide`: довериться душа может только тому, кому отдала сердце.

## 7. Уход

```amae
written by "amae"

soul ana
    meet ben
    tell ben "stay"
    hear ben into answer
    say "ben's answer: " + answer
    say "ana keeps " + scars of ben + " scar, pain " + pain of ben + ":"
    let i = 1
    while i <= scars of ben
        say "  " + scar i of ben
        i = i + 1
    end
end

soul ben
    meet ana
    hear ana into plea
    tell ana "I met someone at the port"
    knowingly leave ana
    say "ben keeps " + scars of ana + " scar: " + scar 1 of ana
end
```

```output
ben's answer: I met someone at the port
ben keeps 1 scar: left ana: stay
ana keeps 1 scar, pain 12:
  ben left: I met someone at the port
```

`leave` окончательно для обоих, и больше ни один из них не сможет дотянуться
до другого. Малые шрамы, которые отношения накопили, пока длились, например от
ран и извинений, исчезают; вместо них каждый уносит от другого один большой
шрам. Шрам того, кого оставили, говорит, кто ушёл и какие последние слова от
него прозвучали, а шрам ушедшего — кого он оставил и какие последние слова
услышал там. Пока отношения живы, `scars of ben` считает их малые шрамы, а
`scar i of ben` читает один из них, считая с единицы. После расставания
`scars of ben` равно 1, пока большой шрам не заживёт, и `scar 1 of ben` читает
его.

`pain of ben` показывает, насколько ярок шрам сейчас. Вначале яркость равна
связи, которая была между ними, умноженной на то, насколько больно было
расставание: уйти больно один раз, быть оставленным — два, внезапное расставание
прибавляет ещё единицу, нарушенные обещания — ещё одну, а отданное сердце
удваивает всё. Ану оставили внезапно, поэтому её боль втрое больше её связи с
Беном. Шрам угасает со временем, и чем он ярче, тем медленнее; всякий раз, когда
душа строит любовь с кем-то другим, он угасает ещё немного. Когда боль падает до
половины прежней, шрам теряет слова и хранит только то, кто ушёл, а когда боль
доходит до нуля, шрам заживает и исчезает.

Некоторые шрамы не заживают никогда. Будет ли шрам таким, решается, когда он
появляется, по хэшу двух имён и текста шрама, поэтому одна и та же программа
даёт один и тот же ответ при каждом запуске и в каждом ядре; чем ярче шрам, тем
это вероятнее. Душа носит не больше трёх таких шрамов, и они делают её
настороженной к душам, похожим на ушедшего, то есть того же рода или любящим
так же. Доверие к такой душе растёт только на каждый второй `warm to` и
упирается в потолок, а любовь с ней строится вдвое медленнее. Настороженность
снимает новый опыт, а не время. Каждые два отрезка близости, в которых другая
душа была тепла и не ранила, поднимают потолок доверия к ней на единицу, а когда
любовь, построенная с такой душой, доходит до 5 и та ни разу не ранила эту
душу, шрам совсем перестаёт настораживать. Рана от этой души отменяет
облегчение. `--feelings` показывает боль каждого расставания, каждый
незаживающий шрам и то, к кому он настораживает.

## 8. Память выцветает

```amae
written by "amae"

soul penelope
    let year = 1999
    let name = "Odysseus"
    let days = 0
    while days < 30
        days = days + 1
    end
    say "she remembers the year " + year + " and the name " + name

    let weaving = 0
    while weaving < 60
        weaving = weaving + 1
        recall year
    end
    say "she recalled the year: " + year + "; the name faded: " + name

    note "who" = "Odysseus"
    wait
    say "what she wrote down does not fade: " + note "who"
end
```

```output
she remembers the year 1990 and the name Odysseu
she recalled the year: 1990; the name faded: Ody
what she wrote down does not fade: Odysseus
```

Переменные выцветают вместе с собственной жизнью души. Каждые пятьдесят
шагов, что переменную никто не трогает, число теряет последнюю цифру, а
строка — последнюю букву. Прочитать переменную значит её тронуть; то же делает
и `recall`, который ради этого только и существует.

В первом цикле `year` и `name` целый месяц шагов никто не трогает, и обе
что-то теряют. Во втором цикле `recall year` сберегает год, а имя, которого
по-прежнему никто не касается, выцветает дальше. `note` же записывает
значение в заметку: заметки не выцветают никогда. Программы, которым приходится много
ждать, хранят самое важное в заметках.

Часть таких потерь компилятор замечает заранее. Он считает шаги между строкой,
которая последней тронула переменную, и строкой, которая её читает, и
предупреждает, если шагов пятьдесят или больше или если между ними лежит цикл,
который переменную ни разу не трогает. Программа при этом компилируется как
обычно. Если сохранить программу выше в файл `penelope.amae`, компилятор
предупредит трижды: о годе и об имени после первого цикла и об имени после
второго. Первое предупреждение выглядит так:

```text
amae: line 10 of penelope.amae: warning: year was last touched at line 4, before the loop at line 7, which does not touch it; the loop can run long enough for year to fade: recall it in the loop, keep it in a note, or declare it durable
```

Предупреждение исчезнет, если вставить в цикл `recall`, записать значение в
заметку или объявить переменную [durable](#24-байты-и-то-что-не-должно-выцветать).
Компилятор считает только те шаги, в которых уверен: сколько душа прождёт
другую, он знать не может, поэтому переменная всё ещё может выцвести без
предупреждения. Переменная окружения `AMAE_FADE_WARNINGS=0` отключает
предупреждения, а в [справочнике](reference.ru.md#выцветание-которое-видит-компилятор)
перечислено, что именно компилятор считает.

## 9. Много душ

```amae
written by "amae"

kind worker
    meet anyone as boss
    hear soul named boss into task
    tell soul named boss task + " squared is " + task * task
end

soul boss
    let i = 1
    while i <= 3
        bring worker named "worker " + i
        i = i + 1
    end
    i = 1
    while i <= 3
        meet soul named ("worker " + i)
        tell soul named ("worker " + i) i + 1
        i = i + 1
    end
    i = 1
    while i <= 3
        hear anyone into result from who
        say who + ": " + result
        i = i + 1
    end
end
```

```output
worker 1: 2 squared is 4
worker 2: 3 squared is 9
worker 3: 4 squared is 16
```

`kind` — это душа, которая ещё не родилась. `bring worker named …` приводит
такую душу в мир под именем, вычисленным во время работы, а `soul named …`
находит душу по такому имени. Новая душа никого не знает: `meet anyone as boss`
встречает того, кто её ищет, и запоминает его имя. `hear anyone into result from who`
слышит того, кто заговорит первым, и сообщает, кто это был.

## 10. Ритуалы

```amae
written by "amae"

ritual gcd a, b
    while b != 0
        let r = a % b
        a = b
        b = r
    end
    give back a
end

ritual factorial n
    if n <= 1
        give back 1
    end
    perform factorial with n - 1 into smaller
    give back n * smaller
end

soul mathematician
    perform gcd with 1071, 462 into g
    say "gcd: " + g
    perform factorial with 20 into f
    say "20! = " + f
end
```

```output
gcd: 21
20! = 2432902008176640000
```

Ритуал — это подпрограмма. Он выполняется от лица души, которая его
совершает, но со своей собственной памятью, где лежат только его параметры;
`give back` завершает ритуал и возвращает значение, а `into` называет
переменную, которая его получит. Ритуалы могут совершать другие ритуалы, в том
числе самих себя.

Пока идёт ритуал, переменные совершившей его души не выцветают: сколько бы
ритуал ни длился, душа возвращается такой же, какой уходила.

## 11. Тишина

```amae
# A rumour passes from soul to soul. Nobody knows how far it went
# until everyone falls silent.

written by "amae"
kind gossip
    meet anyone as teller
    hear soul named teller into rumour
    note "heard" = rumour
    let next = number of part 7 (length of me) of me + 1
    if next <= 5
        bring gossip named "gossip" + next
        meet soul named ("gossip" + next)
        tell soul named ("gossip" + next) rumour + "!"
    end
    wait for silence
    say me + " heard: " + note "heard"
end

soul town
    bring gossip named "gossip1"
    meet soul named "gossip1"
    tell soul named "gossip1" "the miller is rich"
    wait for silence
    say "the town is quiet"
end
```

```output
the town is quiet
gossip1 heard: the miller is rich
gossip2 heard: the miller is rich!
gossip3 heard: the miller is rich!!
gossip4 heard: the miller is rich!!!
gossip5 heard: the miller is rich!!!!
```

Слух проходит через пять душ, и каждая приводит в мир следующую. Никто не
считает, далеко ли он ушёл. `wait for silence` ждёт, пока ни одна душа уже
ничего не сможет сделать, и тогда все, кто ждал тишины, идут дальше вместе.

По тишине Amae и узнаёт, что вычисление, разошедшееся по многим душам,
закончено. Так устроен Amaenetes, планировщик, написанный на Amae: поды
и ноды спорят, пока никому больше нечего сказать, и эта тишина и есть
устойчивое паросочетание.

## 12. Мир

```amae
written by "amae"

soul reader
    let heard = 0
    let longest = ""
    hear world into line
    while line != 0
        heard = heard + 1
        if length of line > length of longest
            longest = line
        end
        hear world into line
    end
    say heard + " lines; the longest: " + longest
end
```

```input
to be
or not to be
that is
```

```output
3 lines; the longest: or not to be
```

`hear world` читает строку со стандартного ввода. Когда ввод кончается, он
отдаёт число `0`. Блок `input` выше — то, что получила эта программа.

Та же программа работает как модуль WebAssembly и на тестовом ядре bare, и там
мир говорит кто-то другой. Хозяин wasm подаёт его событиями мира, как это делают
эталонные хозяева с ключом `--world=input`, а ядро bare читает его из
последовательной линии COM1 до байта `0x04`. В обоих случаях программа говорит
то же самое, что и здесь ([Мир](reference.ru.md#мир)).

## 13. Списки и словари

```amae
written by "amae"

soul librarian
    let shelf = ["Ada", "Oberon"]
    put "Modula-2" into shelf
    shelf[1] = "Ada 83"
    say shelf
    say length of shelf + " books, the second is " + shelf[2]

    let years = {"Ada 83": 1983, "Oberon": 1987}
    years["Modula-2"] = 1978
    remove "Oberon" from years
    say years
    say keys of years
    say place of "Modula-2" in years

    let average = (years["Ada 83"] + years["Modula-2"]) / 2.0
    say "on average " + average + ", or " + whole of average
    say json of {"shelf": shelf, "count": length of shelf}
    let order = meaning of "{\"title\": \"Oberon\", \"copies\": [1, 2]}"
    say order["title"] + " in " + length of order["copies"] + " copies"
end
```

```output
["Ada 83", "Oberon", "Modula-2"]
3 books, the second is Oberon
{"Ada 83": 1983, "Modula-2": 1978}
["Ada 83", "Modula-2"]
2
on average 1980.5, or 1980
{"shelf": ["Ada 83", "Oberon", "Modula-2"], "count": 3}
Oberon in 2 copies
```

Кроме чисел и слов, душа может хранить дроби, списки и словари. Список пишут
в квадратных скобках и считают с единицы; словарь пишут в фигурных скобках, и
ключи в нём — слова, которые хранятся в том порядке, в каком их впервые
записали. `put` добавляет в конец списка, `remove` вынимает элемент из списка
или ключ из словаря, а `x[i] = …` меняет то, что лежит внутри, на любой
глубине. `length of` считает элементы, `keys of` перечисляет ключи, а
`place of` находит, где что лежит, или даёт 0.

Дробь получается из числа с точкой или из всякого вычисления, в котором такое
число участвует: `/ 2.0` делит так, как делят дроби, а `/ 2` между целыми
числами по-прежнему округляет вниз. `whole of` возвращает целую часть, а
`a div b` делит любые два числа и оставляет целую часть: `7.5 div 2` даёт `3`.
Дробь всегда записывается с точкой или порядком и с тем числом цифр,
которого хватает, чтобы отличить её от любой другой дроби, поэтому `2.0` никогда
не похоже на целое число `2`, а `0.1 + 0.2` печатается как
`0.30000000000000004`. `json of`
записывает любое значение в JSON, а `meaning of` читает JSON и превращает его в
списки, словари, числа и слова.

Что душа хранит, то принадлежит ей одной: если положить список в другую
переменную, сказать его другой душе или записать в заметку, он скопируется, и
никто не изменит список за спиной у хозяина. Копирование при этом бесплатно,
пока список никто не меняет: среда выполнения держит один список или словарь
на всех, кто его хранит, и копирует его только для того, кто вносит изменение.
Поэтому прочесть большую заметку в переменную на каждом шаге стоит столько же,
сколько прочесть маленькую. Списки и словари выцветают, как и всё остальное, и
первыми теряют свои последние элементы.

## 14. Вопросы к миру


```amae
written by "amae"

soul clerk
    ask world "date -u +%Y" into year
    say "the world says it is " + (number of year >= 2026)
    ask world "sort" telling "pear\napple\nfig" into sorted
    say lines of sorted
    write "a letter\n" to file "letter.txt"
    append "and a postscript\n" to file "letter.txt"
    read file "letter.txt" into letter
    say length of lines of letter + " lines in the letter"
    listen to world "echo one; sleep 0.1; echo two"
    hear world into first_word
    hear world into second_word
    say first_word + " then " + second_word
end
```

```output
the world says it is 1
["apple", "fig", "pear"]
2 lines in the letter
one then two
```

`ask world` запускает команду и ждёт её ответа — всего, что она напечатала,
без последнего перевода строки. `telling` даёт команде, что прочесть. Команда,
которая кончилась ошибкой, — это [боль](#15-перетерпеть-боль), и душа может её
перетерпеть.

`write` и `append` записывают текст в файл, `read file` забирает весь файл
обратно, а `lines of` разрезает текст на список строк. `listen to world`
запускает команду, которая не умолкает: каждая сказанная ею строка приходит к
`hear world` вместе со строками стандартного ввода. Пока душа ждёт мира, мир
медлит, но не молчит, и программа продолжает жить.

`world "NAME"` — это значение переменной окружения, `now` — время в секундах,
`wait 5 seconds` даёт остальным душам жить, пока эта спит, а `fate 6` бросает
шестигранную кость: выпадает от 0 до 5.

`arguments` — это список слов, с которыми запустили программу:
`./greeter Ana Ben` даёт `["Ana", "Ben"]`, а свои флаги вроде `--feelings`
среда выполнения оставляет себе. Если в окружении задано
`AMAE_CLOCK=monotonic`, `now` и `wait` идут по часам, которые никто не может
перевести назад, и программа, измеряющая длительность чего-либо, не ошибётся,
когда переведут настенные часы
([Аргументы и часы](reference.ru.md#аргументы-и-часы)).

## 15. Перетерпеть боль

```amae
written by "amae"

ritual open_door name
    let doors = {"front": "open"}
    give back doors[name]
end

soul guest
    perform open_door with "front" into state
    say "the front door is " + state
    endure
        perform open_door with "back" into state
        say "this is never said"
    when it hurts as pain
        say "it hurts: " + pain
    end
    endure
        ask world "exit 2" into nothing
    when it hurts as pain
        say "the world refused"
    end
    say "and the guest goes on"
end
```

```output
the front door is open
it hurts: there is nothing under back
the world refused
and the guest goes on
```

Ошибка обрывает программу, если только душа, которая её совершила, не терпит.
`endure` начинает то, что может причинить боль; `when it hurts as pain`
говорит, что делать вместо этого, а причина лежит в `pain`. Что бы ни пошло не
так внутри, как бы глубоко в ритуалах это ни случилось, душа возвращается
туда, где начала терпеть, а ритуалы, в которых она побывала по дороге,
обрываются.

## 16. Изучить файл

```amae
# words.amae: a few rituals to learn from.

written by "amae"
ritual shout text
    ask world "tr a-z A-Z" telling text into loud
    give back loud
end

ritual initials list
    let made = ""
    let i = 1
    while i <= length of list
        made = made + part 1 1 of list[i]
        i = i + 1
    end
    give back made
end
```

```amae
written by "amae"

learn "words.amae"

soul poet
    perform shout with "tainted love" into loud
    say loud
    perform initials with ["soft", "cell"] into short
    say short
end
```

```output
TAINTED LOVE
sc
```

`learn "words.amae"` в начале программы приносит в неё роды и ритуалы
другого файла, будто они были написаны в самой программе. Файл ищут рядом с
программой, потом в библиотеке, `lib/`. Файл, изученный дважды, изучается
один раз, а об ошибке в нём сообщают под его собственным именем:
`amae: line 3 of words.amae: expected 'of'`. Когда программа изучает файл,
называются и её собственные строки, `amae: line 9 of greet.amae, ana: …`, так
что номер строки всегда принадлежит одному файлу и считает строки этого файла.

## 17. Чувства случаются

```amae
written by "amae"

soul ana
    meet ben
    let year = 1999
    hear ben into n
    let i = 0
    while i < 20
        i = i + 1
    end
    say "ana remembers " + year
    give heart to ben
    tell ben "ready"
    hear ben into first_words
    say "resentment toward ben: " + resentment toward ben
    tell ben "why?"
    hear ben into sorry
    say "after the apology: " + resentment toward ben + ", trust " + trust ben + ", scars " + scars of ben
    say scar 2 of ben
    hear ben into soft
    say "intimacy after tenderness: " + intimacy ben
    receive from ben into letter
    say "a letter: " + letter
end

soul ben
    meet ana
    tell ana 47
    hear ana into ready
    knowingly wound ana
    say "ben is ashamed: " + ashamed before ana
    tell ana "that hurt, I know"
    hear ana into why
    apologize to ana for scar 1
    say "ben is ashamed: " + ashamed before ana
    tell ana "I am sorry"
    thank ana
    tell ana "always" tenderly
    send ana "from far away"
end
```

```output
ana remembers 1997
ben is ashamed: 1
resentment toward ben: 1
ben is ashamed: 0
after the apology: 0, trust 1, scars 2
ben apologized for: wounded by ben
intimacy after tenderness: 4
a letter: from far away
```

Чувства не объявляют: они случаются в отношениях и меняют их. Рана оставляет
обиду, и пока обида держится, ответы больше не сближают двух душ. Душа,
ранившая того, кто отдал ей сердце, стыдится. Извинение должно назвать рану,
`apologize to ana for scar 1`: извинение за всё сразу не компилируется. Оно
снимает обиду и стыд и оставляет рядом с раной ещё один шрам, потому что рана
остаётся.

`thank` укрепляет того, кто благодарит, `tell … tenderly` говорит слово, которое
не давит на слушающего, а `send` пишет письмо: оно придёт в свой срок, и
прочтут его через `receive`. Письма от ушедших душ нельзя остановить, можно
только прочесть. Письма, которые душа так и не прочла от души, которая
завершилась или ушла от неё, не становятся отдельными шрамами: они сливаются в
один большой шрам от этой души.

Воспоминание переписывает. Ana помнила 1999 год, а последним, что она
услышала, прежде чем год выцвел, было 47: теперь она помнит 1997. Кроме того,
души отдаляются друг от друга, пока между ними ничего не происходит, и слова
издалека идут дольше; каждая встреча снова их сближает.

## 18. Вместе

```amae
# Two moves together, then one of them withdraws halfway through the second.

written by "amae"
soul ana
    meet ben
    consent to ben
    together with ben
        tell ben "one, two"
        hear ben into reply
        say "ana: " + reply
    apart
        say "ana: we went apart"
    end
    say "ana: the first dance is done"
    together with ben
        tell ben "three"
        hear ben into reply
        say "ana never hears: " + reply
    apart
        say "ana: ben withdrew, so we both stopped"
    end
end

soul ben
    meet ana
    consent to ana
    together with ana
        hear ana into steps
        tell ana steps + ", three"
    apart
        say "ben: we went apart"
    end
    together with ana
        hear ana into steps
        withdraw consent from ana
        say "ben never says this"
    apart
        say "ben: I withdrew"
    end
end
```

```output
ana: one, two, three
ana: the first dance is done
ana: ben withdrew, so we both stopped
ben: I withdrew
```

Что две души делают вместе, требует согласия обеих. `together with ben` ждёт,
пока Ben не дойдёт до `together with ana` и обе не скажут `consent to`; внутри
каждая идёт своей дорогой, а на `end` каждая ждёт другую, так что общее дело
делают либо обе, либо ни одна. Любая из двух может отозвать согласие в любой
миг, даже на полпути: тогда обе останавливаются там, где были, и переходят к
`apart`.

```amae
# Some things anyone trusted may read; some only a heart given lets you near.

written by "amae"
soul ana
    meet ben
    meet cal
    note "song" = "Tainted Love"
    note "fear" = "the sea"
    guard "fear"
    warm to ben
    warm to cal
    give heart to ben
    tell ben "go on"
    tell cal "go on"
end

soul ben
    meet ana
    hear ana into go
    say "ben reads ana's song: " + note "song" of ana
    say "ben crosses ana's boundary: " + note "fear" of ana
    say "crossings with ana: " + crossings with ana
end

soul cal
    meet ana
    hear ana into go
    say "cal reads ana's song: " + note "song" of ana
    endure
        say note "fear" of ana
    when it hurts as pain
        say "cal: " + pain
    end
end
```

```output
ben reads ana's song: Tainted Love
cal reads ana's song: Tainted Love
ben crosses ana's boundary: the sea
crossings with ana: 1
cal: ana keeps fear behind a boundary cal may not cross
```

`note k of S` читает заметку другой души. Для открытой заметки нужно доверие
владельца; заметка за границей, `guard "fear"`, открывается только тому, кому
владелец отдал сердце, и каждое пересечение границы засчитывается с обеих
сторон.

## 19. Как любят

```amae
# The same meeting, lived by souls who love in different ways.

written by "amae"
soul erin is eros
    meet luca
    say "erin at first sight: passion " + passion luca
    promise luca
    say "erin promised: commitment " + commitment luca
    hear luca into promise_words
end

soul luca is ludus
    meet erin
    promise erin
    promise erin
    say "luca promised twice: commitment " + commitment erin
    tell erin "forever"
    meet stella
    tell stella "see you"
end

soul stella is storge
    meet luca
    warm to luca
    warm to luca
    warm to luca
    warm to luca
    cool to luca
    say "stella warmed four times and cooled once: trust " + trust luca
    hear luca into bye
    meet prue
    warm to prue
    warm to prue
    warm to prue
    warm to prue
    hear prue into brace
    wait
    wait
    say "stella, wounded, still trusts prue " + trust prue + " and resents it: " + resentment toward prue
end

soul prue is pragma
    meet stella
    warm to stella
    endure
        give heart to stella
    when it hurts as pain
        say pain
    end
    tell stella "brace yourself"
    knowingly wound stella
    meet aga
    knowingly wound aga
    tell aga "and you"
end

soul aga is agape
    meet prue
    hear prue into heard_words
    say "aga, wounded, still hears: " + heard_words + ", resentment " + resentment toward prue
end
```

```output
erin at first sight: passion 5
luca promised twice: commitment 0
erin promised: commitment 1
stella warmed four times and cooled once: trust 2
prue gives its heart only where it trusts, and trusts stella only 1
stella, wounded, still trusts prue 1 and resents it: 1
aga, wounded, still hears: and you, resentment 0
```

`soul erin is eros` говорит, как душа любит. Стили привязанности, `anxious`,
`avoidant` и `secure` (тревожный, избегающий и надёжный), — это способы ждать:
тревожная душа тратит шаги на то, чтобы спросить, здесь ли ещё другая, а
избегающая опаздывает, даже когда готова. Стили Джона Алана Ли — способы
чувствовать: эрос вспыхивает с первого взгляда и быстро остывает, у людуса
обещания ничего не стоят, сторге медленно начинает доверять и медленно
перестаёт, прагма отдаёт сердце только там, где доверяет, мания ревнует к
каждому слову, а агапе рана не закрывает. Род передаёт свой стиль душам,
которых призывает к жизни.

## 20. Прежде чем души встретятся

Некоторые жизни компилятор отказывается начинать.

```
soul alice
    meet bob
    tell bob "hello"
end

soul bob
    meet alice
    tell alice "hi"
end
```

```
amae: line 3: alice and bob cannot get along: here alice tells bob, but at line 8 bob tells alice
```

Когда две души называют друг друга, компилятор по порядку читает, что каждая
будет делать с другой, и одно должно отвечать другому: сказанные слова —
услышанным, встреча — встрече. Две души, которые обе заговаривают первыми или
обе ждут, когда заговорит другая, не уживутся, и программа не компилируется.
То, что случается после раны или ухода, не сравнивается: дальше это история
самих душ.

Признание, рану и уход не отменишь, поэтому их совершают только сознательно:
`knowingly wound bob`. Без этого слова программа не компилируется. И сердце
отдают одной душе за раз: код, который отдаёт его двум по имени, не забрав у
первой через `take back heart from`, тоже не компилируется; если это
всё-таки случается, через имя, вычисленное во время работы, сердце переходит к
другой, и шрам остаётся и у той, что его потеряла, и у той, что его отдала.

## 21. Долгая любовь

```amae
# A long love: passion is only the spark; love is built, and grows stronger
# every year.
#
# Mira and Teo meet. For two years every day is a date, and passion is full:
# that is the spark, and from then on every stretch of time they spend close
# builds love, and the more love there is, the more each stretch builds. They
# marry, and keep talking every day without running to meet. Twice Teo hurts
# Mira. In the third year it still hurts, and he apologizes; in the eighth,
# love is stronger than the hurt. Every year Mira says where they are.

written by "amae"

ritual season of_whom, year
    let who = of_whom
    give back "year " + year + ": " + phase with soul named who + ", " + bond with soul named who + "; passion " + passion soul named who + ", love " + love for soul named who
end

soul mira
    meet teo
    say "they meet: " + phase with teo + ", " + bond with teo + ", love " + love for teo
    note "year" = 1
    while note "year" <= 10
        note "day" = 1
        while note "day" <= 30
            if note "year" <= 2
                meet teo
            end
            tell teo "how was your day?"
            hear teo into answer
            wait
            wait
            note "day" = note "day" + 1
        end
        if note "year" == 2
            promise teo
            promise teo
            promise teo
        end
        if note "year" == 3 or note "year" == 8
            hear teo into hurtful
            say "      year " + note "year" + ", he hurts her: resentment " + resentment toward teo + ", still open"
            tell teo "that hurt"
            hear teo into sorry
        end
        perform season with "teo", note "year" into said
        say said
        note "year" = note "year" + 1
    end
    say "mira and teo, ten years on: " + bond with teo + ", " + phase with teo
end

soul teo
    meet mira
    note "her scars" = 0
    note "year" = 1
    while note "year" <= 10
        note "day" = 1
        while note "day" <= 30
            if note "year" <= 2
                meet mira
            end
            hear mira into question
            tell mira "better now that you ask"
            wait
            wait
            note "day" = note "day" + 1
        end
        if note "year" == 2
            promise mira
            promise mira
            promise mira
        end
        if note "year" == 3 or note "year" == 8
            note "her scars" = note "her scars" + 1
            knowingly wound mira
            tell mira "I said what I should not have"
            hear mira into how_it_felt
            apologize to mira for scar note "her scars"
            note "her scars" = note "her scars" + 1
            tell mira "I am sorry"
        end
        note "year" = note "year" + 1
    end
end
```

```output
they meet: lust, infatuation, love 0
year 1: attraction, romantic love; passion 6, love 1
year 2: attachment, consummate love; passion 6, love 3
      year 3, he hurts her: resentment 1, still open
year 3: attachment, companionate love; passion 2, love 5
year 4: attachment, companionate love; passion 2, love 9
year 5: love, companionate love; passion 2, love 11
year 6: love, consummate love; passion 3, love 14
year 7: love, consummate love; passion 5, love 21
      year 8, he hurts her: resentment 0, still open
year 8: love, consummate love; passion 6, love 33
year 9: love, consummate love; passion 6, love 40
year 10: love, consummate love; passion 6, love 49
mira and teo, ten years on: consummate love, love
```

Страсть и влюблённость — только искра. С первого взгляда — влечение (`lust`),
два года свиданий наполняют страсть, и с той минуты, как она наполнилась,
каждый срок, который двое проводят рядом, строит любовь; её и показывает
`love for`. Каждый срок строит чуть больше прежнего, потому что чем больше
любви, тем быстрее она растёт.

Когда свидания кончаются, искра остывает, и какое-то время их связь только
дружеская. Любовь вместе с ней не остывает: она строится дальше и проявляется
всё сильнее. На третий год рана ещё причиняет боль, но закрыть Миру уже не
может, а извинение прибавляет к тому, что у них есть; к восьмому году та же
рана не оставляет никакой обиды. Построенная любовь возвращает и огонь: с
шестого года страсть снова теплеет, и между ними совершенная любовь, с каждым
годом всё крепче.

## 22. Во второй раз

```amae
written by "amae"

soul stranger
    first time
        say "I have never been here before."
    end
    if runs > 0
        say "Runs before this one: " + runs
    end
end
```

```output
I have never been here before.
```

И если запустить ещё раз:

```
Runs before this one: 1
```

Amae считает, сколько раз выполнялась каждая программа; `runs` — это число,
а `first time` срабатывает только в первый раз. Счёт привязан к точному тексту
программы, так что стоит изменить в ней хоть один символ, и это уже программа,
которая ни разу не запускалась. Порядок, в котором души делают свои шаги,
сдвигается на одну с каждым запуском, поэтому программа из нескольких душ
всякий раз проживает чуть-чуть другую жизнь.
Начиная со второй жизни, есть ещё и химия: на первой встрече пара получает
чуть больше или чуть меньше страсти, чем велят правила, и по коду никто не
угадает, в какую сторону. Двое, сделавшие всё как следует, на этот раз могут и
не полюбить друг друга. Программа, которая начинается строкой `deterministic`,
при каждом запуске проживает одну и ту же жизнь; так живёт инфраструктура.

## 23. Оператор

```amae
# watchman: cordons a node that stops being ready and lets it work again
# once it is back, but only the nodes it cordoned itself.

written by "amae"

ritual without name, list
    let rest = ""
    let i = 1
    while i <= words of list
        if word i of list != name
            rest = rest + " " + word i of list
        end
        i = i + 1
    end
    give back rest
end

soul watchman
    note "mine" = ""
    hear world into line
    while line != 0
        if word 1 of line == "node"
            let name = word 2 of line
            let ready = word 3 of line == "ready"
            let open = word 4 of line == "schedulable"
            if not ready and open
                say "cordon " + name
                say "log " + name + " is not ready; nobody new goes there"
                note "mine" = note "mine" + " " + name
            end
            if ready and not open and place of name in note "mine" > 0
                say "uncordon " + name
                say "log " + name + " is back"
                perform without with name, note "mine" into rest
                note "mine" = rest
            end
        end
        if line == "end"
            say "done"
        end
        hear world into line
    end
end
```

```input
tick 1
node w1 ready schedulable staying
node w2 notready schedulable staying
node w3 ready cordoned staying
end
tick 2
node w1 ready schedulable staying
node w2 ready cordoned staying
node w3 ready cordoned staying
end
```

```output
cordon w2
log w2 is not ready; nobody new goes there
done
uncordon w2
log w2 is back
done
```

Сторож (`watchman`) выше — настоящий оператор, законченный целиком. В заметке он
помнит, какие ноды закрыл сам, чтобы никогда не открыть ту, которую закрыл
администратор, а чтобы вычеркнуть имя из этого списка, совершает ритуал. Здесь
он слышит кластер строками — так его проверяют. Чтобы присматривать за
настоящим кластером, он читает кластер сам: `learn "kube.amae"` приносит
ритуалы, которые спрашивают kubectl (в контексте из `KUBE_CONTEXT`) и читают
его ответ, а `listen to world` на `kubectl get nodes --watch-only` будит
сторожа всякий раз, когда меняется какая-нибудь нода:

```amae
# watchman.amae: the watchman, looking after a cluster itself.

written by "amae"

learn "kube.amae"

ritual without name, list
    let rest = ""
    let i = 1
    while i <= words of list
        if word i of list != name
            rest = rest + " " + word i of list
        end
        i = i + 1
    end
    give back rest
end

soul watchman
    note "mine" = ""
    listen to world "while :; do kubectl --context '" + world "KUBE_CONTEXT" + "' get nodes --watch-only -o name; sleep 1; done"
    hear world into change
    while change != 0
        perform get_all with "nodes" into nodes
        let i = 1
        while i <= length of nodes
            let name = nodes[i]["metadata"]["name"]
            perform field with nodes[i]["spec"], "unschedulable", 0 into cordoned
            let ready = 0
            let conditions = nodes[i]["status"]["conditions"]
            let k = 1
            while k <= length of conditions
                if conditions[k]["type"] == "Ready"
                    ready = conditions[k]["status"] == "True"
                end
                k = k + 1
            end
            if not ready and not cordoned
                perform kubectl with "cordon " + name into said
                say name + " is not ready; nobody new goes there"
                note "mine" = note "mine" + " " + name
            end
            if ready and cordoned and place of name in note "mine" > 0
                perform kubectl with "uncordon " + name into said
                say name + " is back"
                perform without with name, note "mine" into rest
                note "mine" = rest
            end
            recall nodes
            i = i + 1
        end
        hear world into change
    end
end
```

```
bin/tc watchman.amae && KUBE_CONTEXT=<context> ./watchman --patience=0
```

С `--patience=0` он живёт столько же, сколько кластер.

`kube/parting.amae` — оператор побольше: он бережно отпускает ноду из
кластера, по одному поду за раз, дожидаясь замены каждого.

## 24. Байты и то, что не должно выцветать

Некоторые программы говорят байтами: сетевой пакет, контрольная сумма,
страница памяти. Строки считают символы, а числа не допускают переполнения,
поэтому для такой работы в Amae есть третий вид значений, байты, и несколько
операций, которые считают так, как считает процессор.

```amae
written by "amae"

soul clerk
    let packet = bytes 6
    put u16 513 at 0 in packet
    put u32 3735928559 at 2 in packet
    say packet
    say u16 0 of packet
    say byte 2 of packet

    durable sum = 2166136261
    let i = 0
    while i < length of packet
        sum = low 32 of ((sum bxor byte i of packet) *% 16777619)
        i = i + 1
    end
    let copy_of_sum = sum
    say sum

    let waited = 0
    while waited < 100
        waited = waited + 1
    end
    say "the durable sum: " + sum + ", the copy: " + copy_of_sum
    say "the packet: " + packet
end
```

```output
0102efbeadde
513
239
1484284748
the durable sum: 1484284748, the copy: 1484000000
the packet: 0102efbeadde
```

`bytes 6` создаёт шесть нулевых байтов. `put u16 513 at 0 in packet`
записывает число 513 в два байта по смещению 0, начиная с младшего, как его
хранит процессор, а `u16 0 of packet` читает его обратно. Смещения считаются
с 0, а не с 1, как у списков. `say` показывает байты в шестнадцатеричной
записи, по две цифры на байт.

Цикл вычисляет FNV-1a, известную хэш-функцию. `bxor` — побитовое
«исключающее или», а `*%` умножает по модулю 2⁶⁴: там, где `*` остановил бы
программу, потому что число стало слишком большим, `*%` оставляет младшие 64
бита, как это делает процессор. `low 32 of` оставляет из них младшие 32.

Сумма объявлена как `durable`, поэтому она не выцветает, даже если её долго
никто не читает. Копия — обычная переменная `let`, и через сотню оборотов она теряет
последние цифры, как в главе [Память выцветает](#8-память-выцветает). Байты
тоже не выцветают. То, от чего потом в точности зависит решение, программа
держит в durable-переменных и в байтах, а её отношения выцветают, как всегда.

## 25. Чужая память

Байты — это буфер, который программа создала сама. Но ядру нужна и память,
которую создало не оно: страница, общая с соседним ядром, таблица, которую
загрузчик записал ещё до его старта, регистры устройства. До такой памяти
Amae достаёт только через область — окно на память, выделенную программе, с
постоянной длиной и правом её читать или ещё и писать. Указателей нет:
каждое обращение идёт через область и сверяется с разрешением.

```amae
# beat.amae: a heartbeat counter in a page shared with a neighbour.

written by "amae"

ritual beat page
    put u64 (u64 0 of page) + 1 at 0 in page
end

soul keeper
    let page = region "status page"
    let mine = page
    perform beat with page
    perform beat with mine
    say "beats: " + u64 0 of page
    let seen = bytes 8
    copy 8 from page at 0 to seen at 0
    say seen
    let table = region "partition table"
    say "table starts with " + u32 0 of table
    endure
        put u32 0 at 0 in table
    when it hurts as pain
        say pain
    end
end
```

На обычном компьютере разрешения берутся из файла, который называет
`AMAE_REGIONS`. Каждая строка выделяет одну область: её имя, размер в
байтах, `r` или `rw` и файл, в котором лежит её память:

```
status page, 4096, rw, status.bin
partition table, 64, r, table.bin
```

```
$ head -c 4096 /dev/zero > status.bin
$ printf 'AMAE' > table.bin; head -c 60 /dev/zero >> table.bin
$ bin/tc beat.amae
$ AMAE_REGIONS=grants ./beat
beats: 2
0200000000000000
table starts with 1161907521
u32 at offset 0 is a write into region "partition table", which is granted read-only
$ od -An -tu8 -N8 status.bin
                    2
```

`region "status page"` даёт окно, а `let mine = page` его не копирует: оба
имени и параметр ритуала смотрят на одну и ту же память, поэтому два удара
складываются, а сам файл меняется. В этом и разница с байтами, которые
копируются, куда бы их ни передали. Чтобы забрать байты из области в
собственный буфер, программа пользуется `copy`. Таблица разделов выделена
только для чтения, поэтому запись в неё отвергается с указанием области и
смещения, и ничего не записывается; смещение за концом области отвергается
так же. В ядре та же программа получает области не из файла, а из таблицы
разделов, и оттуда же берёт порты, до которых достают `port "com3"`,
`in u8 of p` и `out u8 x to p`.

Некоторые вещи умеет только инструкция процессора. Для них программа
объявляет функцию на C и компонуется с объектом, в котором она определена:

```
written by "amae"

use c function crc_step whole, whole gives whole

soul clerk
    say crc_step of 0, 97
end
```

```
$ cat crc.c
#include <stdint.h>
int64_t amae_c_crc_step(int64_t crc, int64_t byte) {
    return __builtin_ia32_crc32qi((uint32_t)crc, (uint8_t)byte);
}
$ cc -c -msse4.2 crc.c -o crc.o
$ bin/tc clerk.amae --link crc.o
$ ./clerk
2477592673
```

`use c function` называет функцию, виды её значений, `whole`, `decimal` или
`bytes`, и то, что она возвращает; программа достаёт до символа C
`amae_c_crc_step` и больше ни до чего. Каждый вызов проверяет виды значений
до того, как заработает код на C, поэтому `crc_step of 0, "a"` — ошибка с
номером строки, а не аварийное завершение. Весь мост описан в
[справочнике](reference.ru.md#функции-на-c). Держите его маленьким: всё, что
принимает решения, должно оставаться на Amae.

## 26. Машина внутри машины

Ядра операционной системы исполняют свой протокол как модуль WebAssembly, и
каждое ядро приносит собственный движок. Ядро отношений, написанное на Amae,
приносит `lib/wasm.amae` — интерпретатор WebAssembly, написанный тоже на
Amae. Подключить его может любая программа. Вот модуль с двумя функциями в
текстовой записи, которую `wat2wasm` из WABT превращает в двоичный файл:

```wat
(module
  (func (export "add") (param i32 i32) (result i32)
    local.get 0
    local.get 1
    i32.add)
  (func (export "spin") (param i32) (result i32)
    (loop $again
      local.get 0
      i32.const 1
      i32.sub
      local.tee 0
      br_if $again)
    i32.const 7))
```

Программа читает модуль из области, как ядро читает его из своего
загрузочного образа, и вызывает обе функции:

```amae
# machine.amae: две функции WebAssembly, которые исполняет интерпретатор на Amae.

written by "amae"
learn "wasm.amae"

soul machine
    let m = {}
    perform wasm_load with region "module", 0 into m
    if m["error"] != ""
        say "refused: " + m["error"]
        goodbye with 1
    end
    perform wasm_instance with m, 1 into inst
    let add = m["exports"]["x616464"][2]
    perform wasm_invoke with m, inst, add, [2, 40] into inst
    perform wasm_run with m, inst, 1000 into inst
    perform wasm_status with inst into st
    perform wasm_result with inst into v
    say "add: status " + st + ", result " + v
    let spin = m["exports"]["x7370696e"][2]
    perform wasm_invoke with m, inst, spin, [100] into inst
    let rounds = 0
    st = 5
    while st == 5
        perform wasm_run with m, inst, 200 into inst
        perform wasm_status with inst into st
        rounds = rounds + 1
    end
    perform wasm_result with inst into v
    say "spin: status " + st + " after " + rounds + " runs of 200 instructions, result " + v
end
```

```
$ wat2wasm add.wat -o add.wasm
$ echo "module, $(stat -c %s add.wasm), r, add.wasm" > grants
$ cc -c runtime/kernel/fp.c -o fp.o
$ bin/tc machine.amae --link fp.o
$ AMAE_REGIONS=grants ./machine
add: status 1, result 42
spin: status 1 after 3 runs of 200 instructions, result 7
```

`wasm_load` проверяет весь модуль до того, как что-либо начнёт исполняться,
и возвращает словарь. Если модуль не соответствует WebAssembly 1.0 или
пользуется более поздней возможностью, например SIMD или несколькими
результатами, он отвергается уже здесь с причиной в `"error"`, а не ловушкой
посреди исполнения. Экспорты ищутся по
шестнадцатеричной записи имени (`x616464` для `add`), а числа на входе и на
выходе передаются как 64-битные последовательности битов. Интерпретатору
нужны функции плавающей точки из слоя ядра, поэтому программа собирается
вместе с `fp.o`.

При загрузке код проверяется и заранее разбирается один раз. Загрузчик может
объединить соседние операции в один обработчик, но топливо и подсчёт кодов
операций по-прежнему относятся к исходным инструкциям wasm. Для замеров скорости
протокола есть отдельный `tests/kernel/wasm_speed.py`: он сообщает время
загрузки, а для каждого события — расход топлива и длительность; в режиме ядра
он использует машину QEMU TCG операционной системы.

Внутри интерпретатор — это цикл по обработчикам, и каждый обработчик —
нумерованное мгновение. `mark handler 0` начинает код самой частой инструкции,
`local.get`, а каждый обработчик заканчивается прямым переходом к обработчику
следующей инструкции, номер которого — первый байт её записи:

```
mark handler 0
# LGET
put u64 (u64 (fp + (u32 ((ps shr 20) + 4) of code)) of stk) at (ps band 1048575) in stk
ps = ps + 16777224
return to handler byte (ps shr 20) of code
```

`return to handler e` за один шаг выбирает среди всех мгновений `handler`
мгновение с номером `e`, поэтому душа платит за один оператор там, где цепочка
проверок `if` стоила бы нескольких. Номер, которого нет ни у одного
обработчика, — ошибка, такая же, как любая другая, которую интерпретатор
переживает.


Последний аргумент `wasm_run` — топливо, по одной единице на инструкцию.
`spin` отсчитывает от 100 до нуля, и на это уходит около 500 инструкций,
поэтому первые два запуска заканчиваются статусом 5, когда кончается
топливо, а третий доводит вызов до конца. Между запусками весь вызов вместе
со стеком и текущим местом ждёт в `inst`, а программа тем временем может
делать что угодно. Ядро в такие паузы обслуживает соседей, поэтому модуль,
который долго крутится в цикле, не может заставить ядро замолчать. Состояние
вызова — это просто байты, поэтому его можно записать как снимок и
продолжить в wasm3 или WAMR на другом ядре. Остальное — импорты, события из
договора операционной системы и снимки — описано в
[справочнике](reference.ru.md#libwasmamae).

## 27. Ядро на двух процессорах

Ядро отношений — это программа на Amae, которая работает без операционной
системы под собой, на двух собственных процессорах. На каждом процессоре
живёт свой мир душ, и объявление души говорит, в каком из них она живёт.
Душа `on entry` работает одна, раньше всех остальных, и готовит машину, а
душа `on cpu 1` живёт в мире второго процессора, до которого первый мир
дотягивается только письмами:

```amae
written by "ana"

soul opening is on entry
    say "opening runs alone, on processor " + cpu
end

soul ana
    say "ana starts after opening, on processor " + cpu
end

soul vera is on cpu 1
    say "vera lives on processor 1"
end
```

Если собрать её как обычную программу, она покажет порядок, который
соблюдает ядро. Здесь есть только мир процессора 0, поэтому vera не
запускается вовсе:

```output
opening runs alone, on processor 0
ana starts after opening, on processor 0
```

В ядре душа на входе записывает таблицы страниц в область `"page tables"`.
Когда она заканчивается, ядро сверяет каждое отображение с тем, что
разрешает таблица разделов, загружает таблицы и запускает второй процессор.
Это и делает `kernel/relations.amae` с помощью `lib/kernel/paging.amae`.

Ещё ядро должно отвечать оборудованию. `when interrupt "timer"` ждёт
следующего тика таймера процессора и выполняет тело по разу на каждый тик,
пока душа жива. Тики, пришедшие, пока тело ещё выполняется, учитываются, а
`interrupts "timer"` говорит, сколько их было всего. Так ядро отношений
поддерживает своё сердцебиение:

```
soul heartbeat
    when interrupt "timer"
        let second = (interrupts "timer") / 10
        say "tick " + second
    end
end
```

Прерывания доходят только до ядра, поэтому та же программа, собранная для
hosted или bare, скомпилируется, а при запуске остановится с ошибкой
`no interrupt "timer" reaches this program`; сборка для WebAssembly
отвергнет её сразу.

`make kernel` собирает образ, а `make test-kernel` загружает его в QEMU
рядом с двумя другими ядрами операционной системы. Ядро отношений строит
таблицы страниц, открывает кольца, отправляет каждому соседу письмо о своей
загрузке и раз в секунду сердцебиение, а ещё читает тысячу писем с данными,
которые ему шлёт ядро времени, и проверяет контрольную сумму CRC каждого
письма на Amae:

```
PAGING kernel=relations grants=31 tables=11 pages
CPU kernel=relations cpu=1 apic=6 timer=62496280
HB kernel=relations t=2 beat=1 hears=relations,time,graph
LETTERS from=time to=relations data=1000 bad=0
```

## Куда двигаться дальше

- [Справочник](reference.ru.md): каждая инструкция, каждое правило чувств,
  памяти и времени, со всей точностью.
- `examples/classics`: FizzBuzz, простые числа, сортировка, Ханойские башни,
  обедающие философы и многое другое.
- `examples/a-life.amae`: одна программа, в которой каждое правило языка
  меняет ход истории.
- `amaenetes.amae` и `kube/parting.amae`: планировщик и оператор,
  написанные на Amae, а в [README](../README.ru.md) рассказано, как
  запустить их в кластере.

Программы ядра могут объявить `kl_ho_stop_cpus` и `kl_ho_start_partition` как
функции на C, которые принимают `bytes` и возвращают `whole`. Запрос на передачу
управления собирается из таблицы разделов, а подмену запускают на процессоре 1;
раскладка буфера и возвращаемые значения описаны в разделе справочника о
функциях на C.

Чтобы душа отвечала за признаки жизни ядра, напишите `soul heart is heart` и
отправляйте курьеру местное письмо на каждом интервале сердцебиения. Душа с
другим именем может использовать то же объявление `is heart`. Прежние программы
с `soul heartbeat` продолжают работать: рантайм отмечает отправленные письма, а
не саму работу души.

Хозяин wasm, который сам обрабатывает запросы к машине, начинает с
`perform wasm_debt with 1 into debt`. Ожидающие запросы он смотрит через
`wasm_request`, доставляет модулю свой ответ, а затем вызывает `wasm_settle`,
чтобы убрать этот запрос. Обычный долг по-прежнему отвечает ENOSYS; о копиях
содержимого и формате снимков v2, который включается отдельно, рассказывает
справочник.
