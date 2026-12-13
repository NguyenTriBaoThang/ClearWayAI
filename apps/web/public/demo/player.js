'use strict';

// Presentation time is deliberately slower at decision boundaries. Both panels
// read the same half-second SUMO sample. Camera frames use a separate clock.
function startDemo(data) {
  const $ = (id) => document.getElementById(id);
  const { runs, step, camera, route, advisory } = data;
  const v2 = runs.B4;
  const ev = v2.ev;
  const plan = v2.decision;
  if (
    data.version !== 1 ||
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
      'Tiếp nhận nhiệm vụ',
      'Hai phương án nhận cùng một nhiệm vụ cấp cứu. Xe xuất phát trên đoạn A–B, đón người tại hiện trường và kết thúc ở cổng bệnh viện giả lập.',
    ],
    [
      20,
      40.5,
      'Lập tuyến qua bốn nút',
      'Tuyến mẫu gồm hai chặng trên đồ thị TP.HCM. Sơ đồ SUMO bên dưới chỉ minh họa thứ tự đường và vị trí xe trong mô phỏng.',
    ],
    [
      40,
      41,
      'Quét camera mẫu',
      'Khung 5 chưa có nhãn. Hệ thống hiển thị UNKNOWN khi thiếu dữ liệu. Hãy thử chuyển sang khung kế tiếp để xem vùng đếm được kiểm tra thủ công.',
    ],
    [
      55,
      42,
      'Đọc mật độ trong vùng đếm',
      'Khung 6 có nhãn thủ công ở làn trên. Camera mẫu dùng đồng hồ riêng và không cung cấp dữ liệu cho hai lượt SUMO.',
    ],
    [
      70,
      plan.decision_s,
      'Điều tiết dòng xe tại A và B',
      'V2 tạm hoãn lượt rẽ vào trục chính ở A và kéo dài pha xả tại B. Theo dõi hàng chờ nhánh để thấy tác động của quyết định.',
    ],
    [
      90,
      advisory.valid_from,
      'Phát cảnh báo giả lập',
      'Bản tin chỉ có hiệu lực tại vùng B trong cửa sổ phục vụ. Không có tin nhắn gửi ra ngoài hoặc kết nối tới đèn giao thông công cộng.',
    ],
    [
      110,
      ev.claims[0].t,
      'Kiểm tra mức sẵn sàng',
      'Hai quan sát liên tiếp đủ điều kiện tại làn xe đang đi tới B. Đây là mốc đánh giá cục bộ, không bảo đảm toàn tuyến đã thông.',
    ],
    [
      135,
      ev.claims.at(-1).t,
      'Kiểm tra lại gần nút B',
      'Tín hiệu B được đối chiếu với vùng quan sát và khoảng trống đầu ra. So sánh màu đèn của hai phương án trên cùng một khung thời gian.',
    ],
    [
      155,
      ev.passed_b,
      'Xe V2 đi qua B',
      'Xe V2 đã rời đoạn A–B. Quan sát xe B2 và hàng chờ bên đường trên cùng mốc SUMO.',
    ],
    [
      180,
      ev.scene,
      'Đến hiện trường',
      'Đồng hồ chặng một dừng khi xe bắt đầu đón người. Khoảng thời gian đón người được tách riêng khỏi hai chặng.',
    ],
    [
      200,
      ev.pickup,
      'Chuyển sang chặng bệnh viện',
      'Chặng hai bắt đầu khi xe rời điểm đón. Hai phương án đều đi tiếp qua C và D đến cổng bệnh viện.',
    ],
    [
      235,
      ev.hospital,
      'V2 đến bệnh viện',
      'So sánh hai chặng riêng biệt. Số liệu chỉ mô tả lượt chạy này. Phương án B2 vẫn tiếp tục trên cùng đồng hồ mô phỏng.',
    ],
    [
      260,
      runs.B2.ev.hospital,
      'Theo dõi phục hồi',
      'Cả hai xe đã tới đích. Tiếp tục quan sát các xe dân sự. Chỉ số phục hồi cục bộ tại A–B được tính từ lúc xe ưu tiên qua B.',
    ],
    [
      285,
      v2.clear,
      'Kết thúc lượt V2',
      'Đã hết xe trong bản ghi V2. Kiểm tra hàng chờ cực đại của hai phương án trước khi kết luận về lợi ích điều phối.',
    ],
    [
      300,
      end,
      'Hoàn tất đối chiếu',
      'Đã hết xe ở cả hai lượt. Đây là một cặp thử nghiệm có cùng seed. Mở báo cáo T83 để xem kết quả trên nhiều kịch bản.',
    ],
  ];
  const seconds = (n) => Number(n).toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' s';
  const clock = (s) =>
    [Math.floor(s / 60), Math.floor(s % 60)].map((v) => String(v).padStart(2, '0')).join(':');
  const points = route.points.map((pair) => pair.map((n) => n.toFixed(6)).join(', '));
  $('meta').textContent = 'SUMO · Tải vừa · Seed ' + data.seed + ' · 4 nút giả lập';
  $('origin').textContent =
    data.source + ' · ' + data.scenario + ' · ' + data.recorded + ' · Dữ liệu ' + data.demand.slice(0, 10);
  $('attribution').textContent = route.attribution + ' · Chỉ mô phỏng';
  chapters.forEach(([at, , title], i) => $('jump').add(new Option(clock(at) + ' · ' + title, i)));
  const panels = ['B2', 'B4'].map((key, index) => {
    const card = $('comparison').content.firstElementChild.cloneNode(true);
    document.querySelector('.panels').append(card);
    const title = index ? 'V2 · B4 xả và chặn dòng' : 'B2 · ClearWay cũ';
    card.querySelector('h2').textContent = title;
    const canvas = card.querySelector('canvas');
    canvas.setAttribute('aria-label', title + ' · mô phỏng SUMO');
    return { run: runs[key], ctx: canvas.getContext('2d'), field: (name) => card.querySelector('.' + name) };
  });

  function draw({ run, ctx: c, field }, tick, t) {
    const [signals, queue, vehicle, cars] = run.frames[tick];
    const { ev, decision } = run;
    const x = (m) => 180 + m * 0.9;
    const y = (m) => 158 - Math.sign(m) * Math.min(Math.abs(m) * 3, 28 + Math.abs(m) * 0.53);
    function box(x, y, w, h, color, r = 0) {
      c.fillStyle = color;
      c.beginPath();
      c.roundRect(x, y, w, h, r);
      c.fill();
    }
    function label(value, x, y, color = '#b5cbe0', size = 22) {
      c.fillStyle = color;
      c.textAlign = 'center';
      c.font = '600 ' + size + 'px Segoe UI, Arial';
      c.fillText(value, x, y);
    }
    c.clearRect(0, 0, 1200, 340);
    for (let a = 9; a < 1200; a += 75) for (let b = 8; b < 340; b += 54) box(a, b, 64, 44, '#112336', 5);
    const nodes = [0, 300, 600, 900].map(x);
    for (const px of nodes) box(px - 32, 0, 64, 340, '#24394c');
    box(0, 127, 1200, 62, '#24394c');
    c.strokeStyle = '#55667d';
    c.lineWidth = 2;
    c.setLineDash([10, 12]);
    c.beginPath();
    c.moveTo(0, 158);
    c.lineTo(1200, 158);
    c.stroke();
    c.setLineDash([]);
    const scene = x(run.frames[(ev.scene - data.start) / step][2][0]);
    const start = x(run.frames[(ev.depart - data.start) / step][2][0]);
    if (t > ev.dispatch) {
      box(start, 170, scene - start, 5, '#56c1ff');
      box(scene, 170, 1165 - scene, 5, '#5de5bf');
    }
    for (let i = 0; i < cars.length; i += 2) box(x(cars[i]) - 4, y(cars[i + 1]) - 3, 8, 6, '#f4c68b', 2);
    const colors = { G: '#58f2ac', y: '#ffd17f', r: '#ff707a' };
    nodes.forEach((px, i) => {
      box(px - 46, 55, 92, 46, '#091726', 16);
      label('ABCD'[i], px - 17, 86, '#f4fbff', 26);
      box(px + 4, 66, 24, 24, colors[signals[i]], 12);
    });
    box(nodes[0] - 60, 236, 120, 43, '#091726', 12);
    label('Rẽ A', nodes[0] - 14, 265);
    box(nodes[0] + 25, 247, 20, 20, colors[signals[4]], 10);
    label('◆', scene, 152, '#7cd6ff', 30);
    label('Hiện trường', scene, 222, '#93dafc');
    label('Bệnh viện', 1110, 222, '#80f5ca');
    box(1149, 134, 32, 32, '#69e7c0', 7);
    label('+', 1165, 159, '#092736', 29);
    if (vehicle) {
      const [u, v] = [x(vehicle[0]), y(vehicle[1])];
      box(u - 28, v - 25, 56, 50, '#59ffe645', 20);
      box(u - 18, v - 13, 36, 26, '#f0ffff', 6);
      box(u - 8, v - 2.5, 16, 5, '#d83856');
      box(u - 2.5, v - 8, 5, 16, '#d83856');
    }
    const state =
      t < ev.depart
        ? 'Chờ xuất phát'
        : t < ev.passed_b
          ? 'Đang tới B'
          : t < ev.scene
            ? 'Đã qua B'
            : t < ev.pickup
              ? 'Đang đón người'
              : t < ev.hospital
                ? 'Đi bệnh viện'
                : t < run.clear
                  ? 'Đã tới đích'
                  : 'Hết xe';
    field('state').textContent = state;
    field('first').textContent = t >= ev.scene ? seconds(ev.scene - ev.dispatch) : '—';
    field('second').textContent = t >= ev.hospital ? seconds(ev.hospital - ev.pickup) : '—';
    field('side').textContent = queue + ' xe';
    field('decision').textContent =
      t >= ev.hospital
        ? 'Dừng xe ' + seconds(ev.waiting) + ' · Hàng chờ đỉnh ' + run.metrics.max_side_queue + ' xe'
        : t < decision.decision_s
          ? 'Chưa tới mốc quyết định'
          : decision.veto
            ? 'Không kéo dài pha B · Thiếu sức chứa đầu ra'
            : 'Hoãn rẽ A ' + seconds(decision.gate_s) + ' · Kéo dài pha B ' + seconds(decision.drain_s);
  }

  let position = 0,
    previous = -1,
    manual = null,
    playing = false,
    stamp = 0,
    animation = 0;
  function cameraView(index) {
    const frame = manual ?? (index < 2 ? null : index === 2 ? 5 : 6);
    const sample = camera.samples.find((s) => s.frame === frame);
    $('frame').disabled = frame === null;
    $('image').classList.toggle('pending', frame === null);
    if (frame !== null) $('image').querySelector('img').src = 'data:image/png;base64,' + camera.frames[frame];
    $('density').textContent =
      frame === null
        ? 'Chờ quét camera'
        : sample
          ? sample.state + ' · ' + sample.count + ' xe'
          : 'UNKNOWN · Chưa có nhãn';
    $('sample').textContent =
      frame === null
        ? 'Vùng đếm làn trên'
        : 'Khung ' + frame + ' · ' + (frame / camera.fps).toFixed(2) + ' s';
    $('source').textContent = camera.source_id + ' · Nhãn tay ' + camera.review_date + ' · Độc lập với SUMO';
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
  function render(value) {
    position = Math.max(0, Math.min(300, value));
    const index = chapters.findLastIndex(([at]) => position >= at);
    const [at, begin, title, note] = chapters[index];
    const [next, finish] = chapters[index + 1] ?? [301, end];
    const tick = Math.floor((begin - data.start + ((position - at) / (next - at)) * (finish - begin)) / step);
    const t = data.start + tick * step;
    $('seek').value = position;
    $('elapsed').textContent = clock(position) + ' / 05:00';
    if (index !== previous) {
      previous = index;
      manual = null;
      $('phase').textContent =
        'NHIỆM VỤ ' + advisory.mission_id + '   /   MỐC ' + (index + 1) + ' TRÊN ' + chapters.length;
      $('title').textContent = title;
      $('note').textContent = note;
      $('route').textContent = index
        ? 'NTMK × CMT8 → 3/2 × Lý Thường Kiệt → Chợ Rẫy'
        : 'Điểm xuất phát → Hiện trường';
      $('coordinates').textContent = points[0] + ' → ' + points[1] + (index ? ' → ' + points[2] : '');
      $('jump').value = index;
      $('back').disabled = !index;
      $('next').disabled = index === chapters.length - 1;
      cameraView(index);
    }
    if (tick === lastTick) return;
    lastTick = tick;
    panels.forEach((panel) => draw(panel, tick, t));
    $('sim').textContent = 'Đồng hồ SUMO · ' + seconds(t);
    const start = plan.decision_s;
    $('gate').textContent =
      t < start
        ? 'Chờ quyết định'
        : t < start + plan.gate_s
          ? 'Đang hoãn lượt rẽ tại A'
          : 'Đã trả lượt rẽ tại A';
    $('drain').textContent =
      t < start
        ? 'Theo dõi sức chứa và hàng chờ nhánh.'
        : 'Pha xả B · ' +
          seconds(start) +
          ' – ' +
          seconds(advisory.expires_at) +
          ' · ' +
          (t < advisory.expires_at ? 'Đang chạy' : 'Đã kết thúc');
    $('advice').textContent =
      'VMS mô phỏng · ' +
      (t < advisory.valid_from
        ? 'Chưa phát'
        : t < advisory.expires_at
          ? advisory.message
          : 'Bản tin đã hết hạn');
    const claim = ev.claims.findLast((m) => m.t <= t);
    $('ready').textContent =
      t >= ev.passed_b
        ? 'Đã qua B'
        : !claim
          ? 'Chưa đủ bằng chứng'
          : t === claim.t
            ? 'READY · Làn ' + (Number(claim.lane) + 1)
            : 'Cần kiểm tra lại';
    $('claim').textContent = claim
      ? 'Ghi nhận READY lúc ' + seconds(claim.t) + ' · Nút B, làn ' + (Number(claim.lane) + 1)
      : 'Chờ hai quan sát SUMO liên tiếp.';
    const recovery = v2.metrics.recovery_s;
    $('recovery').textContent =
      t < ev.passed_b
        ? 'Phục hồi A–B · Chưa bắt đầu'
        : t < ev.passed_b + recovery + 5
          ? 'Đang kiểm tra pha và hàng chờ nhánh.'
          : 'A–B phục hồi sau ' + seconds(recovery) + ' kể từ lúc xe qua B. Đã kiểm tra ổn định 5 s.';
  }
  function pause() {
    playing = false;
    cancelAnimationFrame(animation);
    $('play').textContent = position >= 300 ? '↺ Phát lại' : '▶ Phát';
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
    $('play').textContent = 'Ⅱ Tạm dừng';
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
  go(0);
  $('error').hidden = true;
  $('player').hidden = false;
}

try {
  startDemo(window.clearwayRecording);
} catch (error) {
  document.getElementById('error').textContent =
    'Không thể mở bản ghi. Hãy kiểm tra lại bốn tệp của gói demo.';
  console.error(error);
}
