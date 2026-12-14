'use strict';

const language = document.getElementById('language');
const preference = 'clearway.language';
try {
  if (localStorage.getItem(preference) === 'en') language.value = 'en';
} catch {
  // The standalone file also works with storage disabled.
}
function tr(vi, en) {
  return language.value === 'en' ? en : vi;
}
function labels() {
  document.documentElement.lang = language.value;
  document.title = 'ClearWay AI · ' + tr('Demo điều phối ngoại tuyến', 'Offline dispatch demo');
  document.querySelectorAll('[data-en]').forEach(el => {
    el.dataset.vi ??= el.textContent;
    el.textContent = tr(el.dataset.vi, el.dataset.en);
  });
  for (const [selector, en] of Object.entries({
    '.controls': 'Playback controls', '#reset': 'Reset', '#back': 'Previous chapter',
    '#next': 'Next chapter', '#seek': 'Presentation time', '#rate': 'Speed',
    '#jump': 'Choose chapter', '.panels': 'Compare strategies',
  })) {
    const el = document.querySelector(selector);
    el.dataset.vi ??= el.getAttribute('aria-label');
    el.setAttribute('aria-label', tr(el.dataset.vi, en));
    if (el.title) el.title = el.getAttribute('aria-label');
  }
  document.querySelector('#image img').alt = tr(
    'Camera mẫu ClearWay, vùng đếm ở làn trên', 'ClearWay sample camera, upper lane counting area',
  );
}

// Presentation time is deliberately slower at decision boundaries. Both panels
// read the same half-second SUMO sample. Camera frames use a separate clock.
function startDemo(data) {
  const $ = (id) => document.getElementById(id);
  const { runs, step, camera, route, advisory } = data;
  const { led, legs, camera: detector, ...meta } = window.clearwayIntegration;
  const v2 = runs.B4;
  const ev = v2.ev;
  const plan = v2.decision;
  if (
    data.version !== 1 ||
    meta.demand !== data.demand || meta.mode !== data.mode || meta.seed !== data.seed ||
    meta.recorded !== data.recorded || led.mode !== 'EMULATOR' ||
    led.frames.length !== v2.frames.length ||
    led.frames.some((value,i) => value !== v2.frames[i][0].slice(0,4).toUpperCase()) ||
    detector.source !== 'YOLO_INFERENCE' || detector.frames.length !== camera.frames.length ||
    JSON.stringify(legs.map(l => l.edges)) !== JSON.stringify(route.edges) ||
    data.mode !== 'ISOLATED_SUMO' ||
    camera.mode !== 'DEMO_FIXTURE' ||
    !runs.B2.frames.length ||
    runs.B2.frames.length !== v2.frames.length ||
    ![runs.B2, v2].every(
      (run) =>
        run.ev.path[0] === route.path &&
        run.ev.dispatch === data.start &&
        run.frames.length * step + data.start > run.clear,
    )
  )
    throw Error('Recording mismatch');

  const end = Math.max(runs.B2.clear, v2.clear);
  const chapters = [
    [
      0,
      ev.dispatch,
      ['Tiếp nhận nhiệm vụ', 'Receiving the mission'],
      ['Hai phương án nhận cùng một nhiệm vụ cấp cứu. Xe xuất phát trên đoạn A–B, đón người tại hiện trường và kết thúc ở cổng bệnh viện giả lập.', 'Both strategies receive the same emergency call. The ambulance starts on A–B, picks up the patient at the scene and finishes at the simulated hospital gate.'],
    ],
    [
      20,
      40.5,
      ['Lập tuyến qua bốn nút', 'Routing through four junctions'],
      ['Tuyến mẫu gồm hai chặng trên đồ thị TP.HCM. Sơ đồ SUMO bên dưới chỉ minh họa thứ tự đường và vị trí xe trong mô phỏng.', 'This example follows two legs on the HCMC road graph. The SUMO diagram shows road order and vehicle positions in the simulation.'],
    ],
    [
      40,
      41,
      ['Quét camera mẫu', 'Checking the sample camera'],
      ['Khung 5 chưa có nhãn. Hệ thống hiển thị UNKNOWN khi thiếu dữ liệu. Hãy thử chuyển sang khung kế tiếp để xem vùng đếm được kiểm tra thủ công.', 'Frame 5 has no label. Missing data is shown as UNKNOWN. Advance one frame to see the manually reviewed counting area.'],
    ],
    [
      55,
      42,
      ['Đọc mật độ trong vùng đếm', 'Reading traffic density'],
      ['Khung 6 có nhãn thủ công ở làn trên. Camera mẫu dùng đồng hồ riêng và không cung cấp dữ liệu cho hai lượt SUMO.', 'Frame 6 has a manual label for the upper lane. The sample camera runs on its own clock and supplies no data to either SUMO run.'],
    ],
    [
      70,
      plan.decision_s,
      ['Điều tiết dòng xe tại A và B', 'Managing traffic at A and B'],
      ['V2 tạm hoãn lượt rẽ vào trục chính ở A và kéo dài pha xả tại B. Theo dõi hàng chờ nhánh để thấy tác động của quyết định.', 'V2 delays turns onto the main road at A and extends the discharge phase at B. Watch the side queue to see the effect.'],
    ],
    [
      90,
      advisory.valid_from,
      ['Phát cảnh báo giả lập', 'Issuing a simulated advisory'],
      ['Bản tin chỉ có hiệu lực tại vùng B trong cửa sổ phục vụ. Không có tin nhắn gửi ra ngoài hoặc kết nối tới đèn giao thông công cộng.', 'The advisory applies only in zone B during the service window. The demo sends no external messages and has no connection to public signals.'],
    ],
    [
      110,
      ev.claims[0].t,
      ['Kiểm tra mức sẵn sàng', 'Checking readiness'],
      ['Hai quan sát liên tiếp đủ điều kiện tại làn xe đang đi tới B. Đây là mốc đánh giá cục bộ, không bảo đảm toàn tuyến đã thông.', 'Two consecutive observations qualify on the lane approaching B. This local check does not guarantee that the whole route is clear.'],
    ],
    [
      135,
      ev.claims.at(-1).t,
      ['Kiểm tra lại gần nút B', 'Rechecking near B'],
      ['Tín hiệu B được đối chiếu với vùng quan sát và khoảng trống đầu ra. So sánh màu đèn của hai phương án trên cùng một khung thời gian.', 'The signal at B is checked against the observation area and available downstream space. Compare both signal colors at the same instant.'],
    ],
    [
      155,
      ev.passed_b,
      ['Xe V2 đi qua B', 'V2 passes B'],
      ['Xe V2 đã rời đoạn A–B. Quan sát xe B2 và hàng chờ bên đường trên cùng mốc SUMO.', 'The V2 vehicle has left A–B. Check the B2 vehicle and side queue at the same SUMO time.'],
    ],
    [
      180,
      ev.scene,
      ['Đến hiện trường', 'Arriving at the scene'],
      ['Đồng hồ chặng một dừng khi xe bắt đầu đón người. Khoảng thời gian đón người được tách riêng khỏi hai chặng.', 'The first leg ends when pickup starts. Pickup time is recorded separately from both travel legs.'],
    ],
    [
      200,
      ev.pickup,
      ['Chuyển sang chặng bệnh viện', 'Starting the hospital leg'],
      ['Chặng hai bắt đầu khi xe rời điểm đón. Hai phương án đều đi tiếp qua C và D đến cổng bệnh viện.', 'The second leg starts as the vehicle leaves the pickup point. Both strategies continue via C and D to the hospital gate.'],
    ],
    [
      235,
      ev.hospital,
      ['V2 đến bệnh viện', 'V2 reaches the hospital'],
      ['So sánh hai chặng riêng biệt. Số liệu chỉ mô tả lượt chạy này. Phương án B2 vẫn tiếp tục trên cùng đồng hồ mô phỏng.', 'Compare the two legs separately. These figures describe this run only. B2 continues on the same simulation clock.'],
    ],
    [
      260,
      runs.B2.ev.hospital,
      ['Theo dõi phục hồi', 'Monitoring recovery'],
      ['Cả hai xe đã tới đích. Tiếp tục quan sát các xe dân sự. Chỉ số phục hồi cục bộ tại A–B được tính từ lúc xe ưu tiên qua B.', 'Both ambulances have arrived. Watch civilian traffic. Local recovery on A–B is timed from the moment the priority vehicle passes B.'],
    ],
    [
      285,
      v2.clear,
      ['Kết thúc lượt V2', 'V2 run ends'],
      ['Đã hết xe trong bản ghi V2. Kiểm tra hàng chờ cực đại của hai phương án trước khi kết luận về lợi ích điều phối.', 'All vehicles have cleared the V2 network. Compare the peak queues before drawing conclusions about the benefits of coordination.'],
    ],
    [
      300,
      end,
      ['Hoàn tất đối chiếu', 'Comparison complete'],
      ['Đã hết xe ở cả hai lượt. Đây là một cặp thử nghiệm có cùng seed. Mở báo cáo T83 để xem kết quả trên nhiều kịch bản.', 'Both networks are clear. This pair of runs used the same seed. See the T83 report for results across multiple scenarios.'],
    ],
  ];
  const seconds = (n) => Number(n).toLocaleString(tr('vi-VN', 'en-US'), { maximumFractionDigits: 1 }) + ' s';
  const clock = (s) =>
    [Math.floor(s / 60), Math.floor(s % 60)].map((v) => String(v).padStart(2, '0')).join(':');
  const points = route.points.map((pair) => pair.map((n) => n.toFixed(6)).join(', '));
  const panels = ['B2', 'B4'].map((key, index) => {
    const card = $('comparison').content.firstElementChild.cloneNode(true);
    document.querySelector('.panels').append(card);
    const canvas = card.querySelector('canvas');
    return { card, run: runs[key], ctx: canvas.getContext('2d'), field: (name) => card.querySelector('.' + name) };
  });

  function draw({ run, ctx: c, field }, tick, t) {
    const queue = run.frames[tick][1];
    const { ev, decision } = run;
    drawCorridor(c, run, tick, data, tr);
    const state =
      t < ev.depart
        ? tr('Chờ xuất phát', 'Awaiting departure')
        : t < ev.passed_b
          ? tr('Đang tới B', 'Approaching B')
          : t < ev.scene
            ? tr('Đã qua B', 'Past B')
            : t < ev.pickup
              ? tr('Đang đón người', 'Picking up')
              : t < ev.hospital
                ? tr('Đi bệnh viện', 'To hospital')
                : t < run.clear
                  ? tr('Đã tới đích', 'Arrived')
                  : tr('Hết xe', 'Network clear');
    field('state').textContent = state;
    field('first').textContent = t >= ev.scene ? seconds(ev.scene - ev.dispatch) : '—';
    field('second').textContent = t >= ev.hospital ? seconds(ev.hospital - ev.pickup) : '—';
    field('side').textContent = queue + tr(' xe', ' veh');
    field('decision').textContent =
      t >= ev.hospital
        ? tr('Dừng xe ', 'Stopped ') + seconds(ev.waiting) + tr(' · Hàng chờ đỉnh ', ' · Peak queue ') + run.metrics.max_side_queue + tr(' xe', ' veh')
        : t < decision.decision_s
          ? tr('Chưa tới mốc quyết định', 'Awaiting decision')
          : decision.veto
            ? tr('Không kéo dài pha B · Thiếu sức chứa đầu ra', 'No extension at B · Insufficient downstream space')
            : tr('Hoãn rẽ A ', 'Defer turn at A ') + seconds(decision.gate_s) + tr(' · Kéo dài pha B ', ' · Extend phase at B ') + seconds(decision.drain_s);
  }

  let position = 0,
    previous = -1,
    manual = null,
    playing = false,
    stamp = 0,
    animation = 0;
  let shownFrame = null;
  function automaticFrame(index) {
    if (index < 2) return null;
    if (index > 2) return 6;
    // Hold frame 5 at the chapter boundary. Then loop the two-second fixture.
    if (position < 42) return 5;
    return Math.floor((position - 42) * camera.fps) % camera.frames.length;
  }
  function cameraView(index) {
    const frame = manual ?? automaticFrame(index);
    shownFrame = frame;
    const sample = camera.samples.find((s) => s.frame === frame);
    const overlay = $('image').querySelector('svg');
    overlay.querySelectorAll('rect').forEach(box => box.remove());
    const detections = frame === null ? [] : detector.frames[frame];
    for (const {box:[x,y,x2,y2], label, score} of detections) {
      const rect = document.createElementNS(overlay.namespaceURI, 'rect');
      for (const [name,value] of Object.entries({x:x*64, y:y*32, width:(x2-x)*64,
        height:(y2-y)*32, stroke:'#ffca62', 'stroke-width':0.7, fill:'none'})) {
        rect.setAttribute(name,String(value));
      }
      rect.setAttribute('aria-label',label+' '+Math.round(score*100)+'%');
      overlay.append(rect);
    }
    $('yolo').textContent = 'YOLO11s · ' + (frame === null ? tr('Chờ ảnh','Waiting')
      : detections.length ? detections.length + tr(' khung phát hiện',' detections')
      : tr('Không phát hiện · Ùn tắc UNKNOWN','No detections · Congestion UNKNOWN'));
    $('frame').disabled = frame === null;
    $('image').classList.toggle('pending', frame === null);
    if (frame !== null) $('image').querySelector('img').src = 'data:image/png;base64,' + camera.frames[frame];
    $('density').textContent =
      frame === null
        ? tr('Chờ quét camera', 'Awaiting camera scan')
        : sample
          ? tr('Nhãn tay · ', 'Manual · ') + sample.state + ' · ' + sample.count + tr(' xe', ' veh')
          : tr('UNKNOWN · Chưa có nhãn', 'UNKNOWN · Unlabeled');
    $('sample').textContent =
      frame === null
        ? tr('Vùng đếm làn trên', 'Upper lane counting area')
        : tr('Khung ', 'Frame ') + frame + ' · ' + (frame / camera.fps).toFixed(2) + ' s';
    $('source').textContent = camera.source_id + tr(' · Nhãn tay ', ' · Manually labeled ') + camera.review_date + tr(' · Độc lập với SUMO', ' · Independent of SUMO');
    $('frame').onclick = () => {
      manual = (frame + 1) % camera.frames.length;
      cameraView(index);
    };
  }
  for (const [name, points] of [
    ['polygon', camera.roi.road_surface],
    ['polyline', camera.roi.stop_line],
  ])
    $('image')
      .querySelector(name)
      .setAttribute('points', points.map(([x, y]) => x + 0.5 + ',' + (y + 0.5)).join(' '));

  let lastTick = -1;
  function render(value, refresh = false) {
    position = Math.max(0, Math.min(300, value));
    const index = chapters.findLastIndex(([at]) => position >= at);
    const [at, begin, title, note] = chapters[index];
    const [next, finish] = chapters[index + 1] ?? [301, end];
    const tick = Math.floor((begin - data.start + ((position - at) / (next - at)) * (finish - begin)) / step);
    const t = data.start + tick * step;
    $('seek').value = position;
    $('elapsed').textContent = clock(position) + ' / 05:00';
    if (index !== previous || refresh) {
      previous = index;
      if (!refresh) manual = null;
      $('phase').textContent =
        tr('NHIỆM VỤ ', 'MISSION ') + advisory.mission_id + tr('   /   MỐC ', '   /   CHAPTER ') + (index + 1) + tr(' TRÊN ', ' OF ') + chapters.length;
      $('title').textContent = tr(...title);
      $('note').textContent = tr(...note);
      $('route').textContent = index
        ? 'NTMK × CMT8 → 3/2 × Lý Thường Kiệt → Chợ Rẫy'
        : tr('Điểm xuất phát → Hiện trường', 'Origin → Scene');
      $('coordinates').textContent = points[0] + ' → ' + points[1] + (index ? ' → ' + points[2] : '');
      $('jump').value = index;
      $('back').disabled = !index;
      $('next').disabled = index === chapters.length - 1;
      cameraView(index);
    }
    if (manual === null && shownFrame !== automaticFrame(index)) cameraView(index);
    if (!refresh && tick === lastTick) return;
    lastTick = tick;
    panels.forEach((panel) => draw(panel, tick, t));
    const lightNames = {R:tr('đỏ','red'),Y:tr('vàng','yellow'),G:tr('xanh','green')};
    $('led').replaceChildren(tr('V2 · GIẢ LẬP ESP32  ', 'V2 · ESP32 EMULATOR  '));
    $('led').dataset.signals = led.frames[tick];
    for (const [i,light] of [...led.frames[tick]].entries()) {
      const lamp = document.createElement('span');
      lamp.className = 'lamp ' + light;
      lamp.textContent = 'ABCD'[i]+' ●';
      lamp.title = 'ABCD'[i]+' · '+lightNames[light];
      lamp.setAttribute('aria-label', lamp.title);
      $('led').append(lamp);
    }
    const packet = t >= advisory.valid_from && t < advisory.expires_at ? advisory : null;
    $('v2x').textContent = tr('V2X mô phỏng · ', 'Mock V2X · ') + (packet
      ? 'B · #'+packet.sequence+' · '+packet.from_edge+' → '+packet.to_edge
      : tr('Không có bản tin hiệu lực','No active packet'));
    $('sim').textContent = tr('Đồng hồ SUMO · ', 'SUMO clock · ') + seconds(t);
    const start = plan.decision_s;
    $('gate').textContent =
      t < start
        ? tr('Chờ quyết định', 'Awaiting decision')
        : t < start + plan.gate_s
          ? tr('Đang hoãn lượt rẽ tại A', 'Turns deferred at A')
          : tr('Đã trả lượt rẽ tại A', 'Turns restored at A');
    $('drain').textContent =
      t < start
        ? tr('Theo dõi sức chứa và hàng chờ nhánh.', 'Monitoring capacity and the side queue.')
        : tr('Pha xả B · ', 'Discharge at B · ') +
          seconds(start) +
          ' – ' +
          seconds(advisory.expires_at) +
          ' · ' +
          (t < advisory.expires_at ? tr('Đang chạy', 'Active') : tr('Đã kết thúc', 'Ended'));
    $('advice').textContent =
      tr('VMS mô phỏng · ', 'Simulated VMS · ') +
      (t < advisory.valid_from
        ? tr('Chưa phát', 'Not issued')
        : t < advisory.expires_at
          ? tr(advisory.message, 'Priority vehicle approaching. Follow traffic signals and instructions from officials.')
          : tr('Bản tin đã hết hạn', 'Advisory expired'));
    const claim = ev.claims.findLast((m) => m.t <= t);
    $('ready').textContent =
      t >= ev.passed_b
        ? tr('Đã qua B', 'Past B')
        : !claim
          ? tr('Chưa đủ bằng chứng', 'Insufficient evidence')
          : t === claim.t
            ? tr('READY · Làn ', 'READY · Lane ') + (Number(claim.lane) + 1)
            : tr('Cần kiểm tra lại', 'Recheck required');
    $('claim').textContent = claim
      ? tr('Ghi nhận READY lúc ', 'READY recorded at ') + seconds(claim.t) + tr(' · Nút B, làn ', ' · Junction B, lane ') + (Number(claim.lane) + 1)
      : tr('Chờ hai quan sát SUMO liên tiếp.', 'Waiting for two consecutive SUMO observations.');
    const recovery = v2.metrics.recovery_s;
    $('recovery').textContent =
      t < ev.passed_b
        ? tr('Phục hồi A–B · Chưa bắt đầu', 'A–B recovery · Pending')
        : t < ev.passed_b + recovery + 5
          ? tr('Đang kiểm tra pha và hàng chờ nhánh.', 'Checking the phase and side queue.')
          : tr('A–B phục hồi sau ', 'A–B recovered ') + seconds(recovery) + tr(' kể từ lúc xe qua B. Đã kiểm tra ổn định 5 s.', ' after passing B. Stability verified for 5 s.');
  }
  function pause() {
    playing = false;
    cancelAnimationFrame(animation);
    $('play').textContent = position >= 300 ? tr('↺ Phát lại', '↺ Replay') : tr('▶ Phát', '▶ Play');
  }
  function go(value) {
    render(value);
    pause();
  }
  function update(now) {
    if (!playing) return;
    render(position + ((now - stamp) / 1000) * Number($('rate').value));
    stamp = now;
    if (position >= 300) pause();
    else animation = requestAnimationFrame(update);
  }
  $('play').onclick = () => {
    if (playing) return pause();
    if (position >= 300) render(0);
    playing = true;
    stamp = performance.now();
    $('play').textContent = tr('Ⅱ Tạm dừng', 'Ⅱ Pause');
    animation = requestAnimationFrame(update);
  };
  $('seek').oninput = (e) => go(Number(e.target.value));
  $('jump').onchange = (e) => go(chapters[e.target.value][0]);
  $('next').onclick = () => go(chapters[previous + 1][0]);
  $('back').onclick = () => go(chapters[previous - 1][0]);
  $('reset').onclick = () => go(0);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) pause();
  });
  function applyLanguage() {
    labels();
    $('eta').textContent = tr('ETA thông thoáng · ', 'Free-flow ETA · ') +
      legs.map(l => seconds(l.eta_s)).join(' / ') + ' · ' + tr('đồ thị TP.HCM','HCMC graph');
    $('meta').textContent = tr('SUMO · Tải vừa · Seed ', 'SUMO · Moderate load · Seed ') + data.seed + tr(' · 4 nút giả lập', ' · 4 simulated junctions');
    $('origin').textContent =
      data.source + ' · ' + data.scenario + ' · ' + data.recorded + tr(' · Dữ liệu ', ' · Data ') + data.demand.slice(0, 10);
    $('attribution').textContent = route.attribution + tr(' · Chỉ mô phỏng', ' · Simulation only');
    $('jump').replaceChildren();
    chapters.forEach(([at, , title], i) => $('jump').add(new Option(clock(at) + ' · ' + tr(...title), i)));
    panels.forEach(({ card, ctx }, index) => {
      const title = index ? tr('V2 · B4 xả và chặn dòng', 'V2 · B4 drain and gate') : tr('V1 · B2 ClearWay cũ', 'V1 · B2 Original ClearWay');
      card.querySelector('h2').textContent = title;
      ctx.canvas.setAttribute('aria-label', title + tr(' · mô phỏng SUMO', ' · SUMO simulation'));
    });
    render(position, true);
    if (playing) $('play').textContent = tr('Ⅱ Tạm dừng', 'Ⅱ Pause');
    else pause();
  }
  language.onchange = () => {
    try { localStorage.setItem(preference, language.value); } catch { /* Session only. */ }
    applyLanguage();
  };
  applyLanguage();
  $('error').hidden = true;
  $('player').hidden = false;
}

try {
  startDemo(window.clearwayRecording);
} catch (error) {
  labels();
  document.getElementById('meta').textContent = tr('Mô phỏng SUMO · Không điều khiển đèn thật', 'SUMO simulation · No real signal control');
  document.getElementById('error').textContent =
    tr('Không thể mở bản ghi. Hãy kiểm tra lại sáu tệp của gói demo.', 'Cannot open recording. Check all six demo files.');
  console.error(error);
}
