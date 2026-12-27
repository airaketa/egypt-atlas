# Стамбул — подготовка озвучки, Sound / голос № 2

Дата: 27 декабря 2026. Ревизия исходного материала: evergreen-atlas-2026-12-27-turkey-v2-qa. Пользователь выбрал низкий женский документальный голос из демонстрационных образцов (Sound). Генератор Edge и его прежний голос не изменены; идентификатор приватного голоса Sound в репозиторий не включать.

- JSON содержит 367 словоформ с подсказками и контекстные правила для 23 дорожек. Обычное написание в текстах сохранено; пометки передаются только синтезатору.
- Контекстные омографы разобраны отдельно: ку́пола (род. ед.) / купола́ (мн.), сто́ит / стои́т, за́мок (здание). Нормативное кибла́ / киблы́ и Долмабахче́ выбраны вместо конкурентных вариантов.
- Пунктуация и лексическая последовательность не меняются, допускаются только знаки ударения, восстановление ё при одинаковой лексеме, пробелы для сегментации. При различиях скрипт останавливается.
- Редкие турецкие и исторические имена неоднозначны. В тех случаях, когда надёжная русская норма не найдена, использован традиционный/родноязычный вариант с обязательной слуховой проверкой, либо принудительное ударение не задано.
- Проверка программы подготовки: 118 дорожек, 462 секции, 16 805 слов, 844 пометки ударения. Плановая длительность ~142 мин с паузами; это не фактическая длительность готовых файлов.
- `python tools/prepare_turkey_sound_queue.py --out /tmp/atlas_turkey_sound_queue.json` формирует очередь полного материала, её исходный SHA-256 и SHA размеченного текста, временные подсказки для отдельных секций. Это подготовка, не автоматический вызов Sound и не GitHub Actions.
- Пилот: IST-HAGIA-SOPHIA-01--main и IST-DOLMABAHCE-01--main озвучены тем же голосом тремя независимо синтезированными блоками каждый, соединёнными без вырезания речи, с выравниванием уровня. Проверены соответствие поданного текста источнику и техническое декодирование. Слуховое подтверждение этих двух дорожек ещё необходимо; не отмечать их как финальные. Sound может не выполнить указанные ударения, пропустить слова или менять просодию. Приватные continuation-файлы сохранены отдельно.
- Перед загрузкой финальных MP3 в приложение необходимы слуховая проверка и проверка текстовой полноты; в новой ревизии необходимо согласованно поменять метаданные голоса и записи происхождения. Не писать sidecar хеш исходного текста до проверки произнесённого содержания. Публикацию пока не запускать.

## Проверенные источники и решения
- Нормативный словарь русских топонимов ИРЯ РАН: https://ruslang.ru/sites/default/files/doc/normativnyje_slovari/Slovar_toponimov.pdf — Долмабахче́, Кадыкёй, Бейоглу́, Гёбекли́-Тепе́.
- Нормативный орфографический словарь ИРЯ РАН: https://ruslang.ru/sites/default/files/doc/normativnyje_slovari/orfograficheskij_slovar.pdf#page=995 — кибла́, -ы́.
- Российская историческая энциклопедия: https://history.ru/encyclopedia/yustinian-i — Юстиниа́н.
- Большая российская энциклопедия: https://old.bigenc.ru/geography/text/1879907 — Босфо́р, https://old.bigenc.ru/fine_art/text/2002414 — Изни́к, https://old.bigenc.ru/religious_studies/text/5845805 — Феодо́сий.
- Сулейма́ние — подсказка, ориентированная на турецкое произношение; встречается также Сулеймание́. Нужно отдельно послушать. Долмабахче́ — русская нормативная форма, а не турецкая позиция ударения.

## Примечания трёх редакторских проверок


### atlas_stress_old_notes.txt

Old town: 5 attractions. Stress marks only for words actually occurring in the TXT guide corpus; dictionary key casefolded. Compound/hyphen keys contain the entire word; replace via longest match. 
Verified proper names/terms: Тутмо́с — BSE https://gufo.me/dict/bse/Тутмос; Босфо́р — BRE https://old.bigenc.ru/geography/text/1879907; Изни́к — BRE https://old.bigenc.ru/fine_art/text/2002414; Сина́н — biographical dictionary https://biograficheskiy_slovar.academic.ru/6222/Синан; Де́исус (also деису́с, chosen Byzantine pronunciation) — https://azbyka.ru/otechnik/Spravochniki/vizantijskij-slovar/880; Миле́т — https://simposium.ru/ru/node/5266; Феодо́сий — https://old.bigenc.ru/religious_studies/text/5845805; Анфи́мий — Greek name Ἀνθέμιος https://pravenc.ru/text/АНФИМОМ.html; Топкапы́/Топкапи́ — https://ru.wikipedia.org/wiki/Топкапы; Turkish and Arabic personal-name pronunciation can vary by nationality — https://gramota.ru/biblioteka/slovari/slovar-sobstvennyh-imyon/pravila-postanovki-udareniya-v-sobstvennykh-imenakh-zaimstvovannykh-iz-drugikh-yazykov; трено́жник and карту́ш — MAS, https://lexicography.online/explanatory/mas/т/треножник and https://lexicography.online/explanatory/mas/к/картуш; ага́ and аги́ (title) — https://gramota.ru/meta/aga_23.h2.
Rare/unclear pronunciation left unforced pending auditory review or a reliable native pronunciation: Менхеперра (ancient Egyptian conventional pronunciation), Ат-Мейданы, Седефкяр, тессера, сполии, мукарны, шерефе, кюллие, валиде-султан, Гиллий, Баб-юс Сааде, Куббеалты, Эндерун, Йеребатан Сарайы, Хасана, Аргира. 
Дополнение: кибла́, -ы́ — нормативный академический словарь ИРЯ РАН https://ruslang.ru/sites/default/files/doc/normativnyje_slovari/orfograficheskij_slovar.pdf#page=995 (слово киблы́ добавлено).

### atlas_stress_bazaar_notes.txt

Стамбульские тексты grand-bazaar, suleymaniye, rustem-pasha, spice-bazaar, fener-balat: mapping keys in /tmp/atlas_stress_bazaar.json occur in exact narration texts, lowercased, including whole hyphenated compounds.
Verified:
- Изни́к — БРЭ, https://old.bigenc.ru/fine_art/text/2002414 and Turkish IPA /izˈnic/ https://en.wiktionary.org/wiki/%C4%B0znik
- Сулейма́ние — Turkish IPA /sy.ɫej.ˈmaː.ni.je/ https://tr.wiktionary.org/wiki/S%C3%BCleymaniye. Russian stress based on original Turkish pronunciation (not separately attested authoritative Russian stress).
- Паммака́ристос — Greek Παμμακάριστος; see Orthodox encyclopedia https://pravenc.ru/text/%D0%9F%D0%B0%D0%BD%D0%B0%D0%B3%D0%B8%D0%B8%20%D0%9F%D0%B0%D0%BC%D0%BC%D0%B0%D0%BA%D0%B0%D1%80%D0%B8%D1%81%D1%82%D0%BE%D1%81%20%D0%BC%D0%BE%D0%BD%D0%B0%D1%81%D1%82%D1%8B%D1%80%D1%8C.html
- Фене́р — Turkish common word IPA /feˈnæɾ/ https://tr.wiktionary.org/wiki/fener, but place-name stress may deviate. Used this provisional pronunciation.
- Some Turkish names and technical words have NO reliable Russian-accented source (Бала́т, Бедесте́н, Капалы́-чаршы́, Мы́сыр-чаршы́, Сафи́е, Вали́де, кюллие́, Мима́р, Йе́ни-джами́, Ахри́да, Дима́диса, Богори́ди, Овсе́п). These are pronunciation-guided suggestions, not all verified. For obscure family names, check audio before claiming exactness; Димадис and Богориди inferred from corresponding Greek Δημάδης and Βογορίδης, Овсеп from Armenian name with final stress.
- Turkish accent research (not individual words): https://linguistics.berkeley.edu/~inkelas/Papers/OflazerInkelas2006Offprint.pdf; https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2016.00007/full. RTUK's https://arsivdosya.rtuk.gov.tr/assets/Icerik/BilgiMerkezi/TeleffuzSozlugu/telaffuz-sozlugu-2202.pdf uses acute to show vowel quality, not stress, so not useful as sole stress proof.
- Homograph "купола" is deliberately excluded: plural nominative купола́ in "купола султанских мечетей", genitive singular ку́пола in "вокруг купола". "замок" deliberately excluded globally, but this exact text IST-FENER-BALAT-02/main.txt uses за́мок (building) in "принять за замок или собор". 
- Use the mapped ё forms only in narration input. Files original formatting and text should remain unchanged.
Дополнение: native Turkish Mısır stem first-syllable stress evidenced by IPA in the inflected proper-name entries https://tr.wiktionary.org/wiki/M%C4%B1s%C4%B1r%27%C4%B1 and https://tr.wiktionary.org/wiki/M%C4%B1s%C4%B1r%27%C4%B1n, so Мы́сыр is better supported. For Safiye sources disagree: https://youpronounce.it/islamic-history/safiye-sultan/ suggests [safiˈje], but is not an authoritative Russian reference. Сафи́е remains marked provisional by Russian/Arabic tradition; local Turkish Сафие́ may be more suitable if prioritizing native pronunciation.

### atlas_stress_bosphorus_notes.txt

Сфера: 36 существующих .txt дорожек (Галата, Истикляль—Таксим, Долмабахче, Босфор—Кадыкёй; радиорассказы Турции и Стамбула). Проверено совпадение ключей со словами в исходниках. JSON предназначен исключительно для слоя синтеза; исходные тексты не редактировались. Все значения написаны строчными, регистр следует сохранять при подстановке. Дефисные ключи нужно обрабатывать как цельные лексемы, иначе некоторые не сработают. Не подменять ё на е автоматически.

Проверенные нестандартные ударения:
* Босфо́р — Большая российская энциклопедия https://old.bigenc.ru/geography/text/1879907 .
* Анкара́ (русская форма) — https://ru.wiktionary.org/wiki/Анкара ; турецкое Ánkara имеет первое ударение, но использована русская норма. Анато́лия — https://govorit.moscow/udarenie/anatoliya-66302/ .
* Та́ксим — A. Göksel и C. Kerslake, Turkish: A Comprehensive Grammar, p. 27 https://viraturkish.com/wp-content/uploads/2023/11/Turkish-comprehensive-grammar.pdf ; F. N. K. Ketrez, A Student Grammar of Turkish https://zebrablinds.ir/wp-content/uploads/2025/09/Turkish-A-Student-Grammar-of-Ketrez.pdf . Турецкое имя площади/района, не нарицательное taksim; встречающееся русское Такси́м не выбрано.
* Долмабахче́ — нормативный словарь русских топонимов: https://ruslang.ru/sites/default/files/doc/normativnyje_slovari/Slovar_toponimov.pdf#page=145 ; нативное [doɫˈmabahtʃe] по https://en.wikipedia.org/wiki/Dolmabah%C3%A7e_Palace ; также dol-MAH-bah-cheh https://dmccreary.github.io/mediterranean-travels/appendices/pronunciation-guide/ . Для русской озвучки выбрана норма словаря, а не ударение оригинального языка.
* Бейоглу́ — российская норма, словарь топонимов ИРЯ РАН https://ruslang.ru/sites/default/files/doc/normativnyje_slovari/Slovar_toponimov.pdf#page=49 (там же Пе́ра); турецкое /ˈbe.joː.ɫu/ https://en.wiktionary.org/wiki/Beyo%C4%9Flu отличается. Выбрана русская норма.
* Гёбекли́-Тепе́ — нормативный словарь ИРЯ РАН https://ruslang.ru/sites/default/files/doc/normativnyje_slovari/Slovar_toponimov.pdf#page=122 .
* Анкара́, Бу́рса, Эди́рне также подтверждены словарём ИРЯ РАН (соответственно страницы PDF 29, 71, 496).
* Кара́кёй — турецкое [kaˈɾacøj] https://en.wikipedia.org/wiki/Karak%C3%B6y . Однако ё по-русски обычно притягивает ударение; прослушать итоговое произношение отдельно. Если русское аудио лучше с привычным Каракёй, можно оставить написание без принудительного акцента.
* Гала́та/Гала́тская — советская историческая энциклопедия (перепечатка) https://my-dict.ru/dic/sovetskaya-istoricheskaya-enciklopediya/2109899-galata/ ; в русскоязычном употреблении встречаются различные формы, в том числе Галаты́. Выбран последовательный вариант.
* Бу́рса — грамматика СПбГУ, пример Búrsa https://pureportal.spbu.ru/files/114099162/_._.pdf p. 92.
* Изни́кские — нативное /izˈnic/ https://en.wiktionary.org/wiki/%C4%B0znik ; словарь Collins даёт английское /ɪzˈnɪk/ https://www.collinsdictionary.com/dictionary/english/iznik .
* Халкедо́н — в ЭСБЕ указана древнегреческая форма Χαλχηδών https://ru.wikisource.org/wiki/ЭСБЕ/Халкедон .
* Кадыкё́й — русская форма также зафиксирована в нормативном словаре топонимов https://ruslang.ru/sites/default/files/doc/normativnyje_slovari/Slovar_toponimov.pdf ; ё обычно несёт ударение; нативное произношение с последним ударением в https://www.howtopronounce.com/turkish/kad%C4%B1k%C3%B6y , но это источник с пользовательскими данными, не словарь.
* Остальные распространённые имена и русские термины размечены по обычной русской фонетике и/или стандартным правилам исходного языка, не каждое слово имеет отдельный проверенный словарный источник.

Не подтверждены достаточно надёжно; оставить модели обычное чтение вместо неподтверждённой принудительной разметки:
Алтыйол, Гези, Гранд-рю-де-Пера, Эминёню, Инёню, Хереке, Хатлары, Шехир, Муайеде, Хаттуса (БРЭ даёт форму ХАТТУСА́С, алиас Хаттуса https://old.bigenc.ru/world_history/text/4730981 ; но русская вариативность), Мегара, Наум, Бальяны, Каноника, Занно, Зографос, Клеантис, Никогос.
Не включены пересекающиеся с другими специалистами Айя-София/Топкапы/Сулеймание/Султанахмет; использовать их проверенные версии.
