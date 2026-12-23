
/* FaceTrack Live Dashboard */
document.addEventListener('DOMContentLoaded', async () => {
  function localDateString(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');

    return `${year}-${month}-${day}`;
}


function getCurrentWeekRange() {

    const today = new Date();

    // Monday is the first day of the week.
    const mondayOffset = (today.getDay() + 6) % 7;

    const monday = new Date(
        today.getFullYear(),
        today.getMonth(),
        today.getDate() - mondayOffset
    );

    const sunday = new Date(
        monday.getFullYear(),
        monday.getMonth(),
        monday.getDate() + 6
    );

    return {
        start_date: localDateString(monday),
        end_date: localDateString(sunday)
    };
}

function renderAttendanceOverview(data) {

    const barsContainer = document.getElementById(
        'attendanceOverviewBars'
    );

    const averageDisplay = document.getElementById(
        'weeklyAttendanceAverage'
    );

    const activeDaysDisplay = document.getElementById(
        'weeklyAttendanceActiveDays'
    );

    const noteDisplay = document.getElementById(
        'attendanceOverviewNote'
    );

    if (!barsContainer) return;


    const days = Array.isArray(data.days) ? data.days : [];

    const average = Number(data.average_rate) || 0;

    const activeDays = Number(data.active_days) || 0;

    const eligibleStudents = Number(
        data.eligible_students
    ) || 0;


    // Update average attendance.
    if (averageDisplay) {
        averageDisplay.textContent = `${average.toFixed(1)}%`;
    }


    // Show how many days contributed to the average.
    if (activeDaysDisplay) {
        activeDaysDisplay.textContent =
            `${activeDays} active days`;
    }


    // Show the population used in the calculation.
    if (noteDisplay) {

        noteDisplay.textContent = eligibleStudents
            ? `Based on ${eligibleStudents} completed enrollments`
            : 'No completed biometric enrollments yet';
    }


    // Remove the old bars before rendering new ones.
    barsContainer.replaceChildren();


    if (!days.length) {

        const emptyMessage = document.createElement('div');

        emptyMessage.className = 'trend-empty';
        emptyMessage.textContent =
            'No attendance data available for this week.';

        barsContainer.appendChild(emptyMessage);

        return;
    }


    // Generate each day's bar using actual attendance data.
    days.forEach(day => {

        const rate = Math.max(
            0,
            Math.min(100, Number(day.rate) || 0)
        );

        const group = document.createElement('div');

        group.className = 'bar-group';


        // Create the bar.
        const bar = document.createElement('div');

        bar.className = rate > 0
            ? 'bar'
            : 'bar bar-muted';

        bar.style.height = `${rate}%`;


        // Display the percentage above the bar.
        const percentage = document.createElement('span');

        percentage.textContent = `${rate.toFixed(0)}%`;

        bar.appendChild(percentage);


        // Helpful tooltip when hovering over a bar.
        bar.title =
            `${day.date}: ${day.attended_students} of ` +
            `${eligibleStudents} students attended (${rate.toFixed(1)}%)`;


        // Create the weekday label.
        const label = document.createElement('small');

        label.textContent = day.label;


        // Assemble the bar group.
        group.appendChild(bar);
        group.appendChild(label);

        barsContainer.appendChild(group);

    });


    // Update the chart's accessibility description.
    const chart = barsContainer.closest('.bar-chart');

    if (chart) {
        chart.setAttribute(
            'aria-label',
            `Weekly attendance rate. Average: ${average.toFixed(1)} percent.`
        );
    }
}

async function loadAttendanceOverview() {

    const barsContainer = document.getElementById(
        'attendanceOverviewBars'
    );

    if (!barsContainer) return;

    try {

        // Calculate the current Monday-to-Sunday range.
        const week = getCurrentWeekRange();


        // Retrieve actual attendance overview from Python.
        const data = await FaceTrackAPI.getAttendanceOverview(
            week
        );


        // Render the returned data.
        renderAttendanceOverview(data);


    } catch (error) {

        console.error(
            '[FaceTrack Attendance Overview]',
            error
        );

        barsContainer.replaceChildren();

        const errorMessage = document.createElement('div');

        errorMessage.className = 'trend-empty';

        errorMessage.textContent =
            'Unable to load attendance overview.';

        barsContainer.appendChild(errorMessage);


        const averageDisplay = document.getElementById(
            'weeklyAttendanceAverage'
        );

        if (averageDisplay) {
            averageDisplay.textContent = '—';
        }

        const noteDisplay = document.getElementById(
            'attendanceOverviewNote'
        );

        if (noteDisplay) {
            noteDisplay.textContent = 'Attendance data unavailable';
        }
    }
}
  const statsGrid = document.querySelector('.stats-grid');

  if (!statsGrid || !window.FaceTrackAPI) return;

  const statElements = [
    ...statsGrid.querySelectorAll('.stat-value')
  ];

  const showMessage = (message, type = 'info') => {
    let banner = document.querySelector('#dashboard-api-status');

    if (!banner) {
      banner = document.createElement('div');
      banner.id = 'dashboard-api-status';
      banner.setAttribute('role', 'status');

      banner.style.cssText = `
        padding: 12px 16px;
        margin-bottom: 18px;
        border-radius: 10px;
        font-size: 14px;
      `;

      statsGrid.before(banner);
    }

    banner.textContent = message;

    banner.style.background =
      type === 'error' ? '#fff0f0' : '#eef8f2';

    banner.style.color =
      type === 'error' ? '#a12626' : '#176b50';
  };

  const formatNumber = value =>
    Number(value || 0).toLocaleString();

  const formatDate = value => {
    if (!value) return '—';

    const date = new Date(value.replace(' ', 'T'));

    return Number.isNaN(date.getTime())
      ? value
      : date.toLocaleDateString(undefined, {
          month: 'short',
          day: 'numeric',
          year: 'numeric'
        });
  };

  const formatTime = value => {
    if (!value) return '—';

    const date = new Date(value.replace(' ', 'T'));

    return Number.isNaN(date.getTime())
      ? value
      : date.toLocaleTimeString(undefined, {
          hour: '2-digit',
          minute: '2-digit'
        });
  };

  function updateRecentAttendance(records) {
    const tbody = document.querySelector(
      '.recent-panel tbody'
    );

    if (!tbody) return;

    tbody.replaceChildren();

    if (!records.length) {
      const row = document.createElement('tr');
      const cell = document.createElement('td');

      cell.colSpan = 5;
      cell.textContent = 'No attendance records found yet.';
      cell.style.textAlign = 'center';
      cell.style.padding = '24px';

      row.appendChild(cell);
      tbody.appendChild(row);
      return;
    }

    records.slice(0, 5).forEach(record => {
      const row = document.createElement('tr');

      const studentCell = document.createElement('td');
      const studentWrapper = document.createElement('div');
      studentWrapper.className = 'student-cell';

      const avatar = document.createElement('div');
      avatar.className = 'avatar avatar-purple';

      const name = record.full_name || 'Unknown Student';

      avatar.textContent = name
        .split(/\s+/)
        .slice(0, 2)
        .map(part => part[0] || '')
        .join('')
        .toUpperCase();

      const details = document.createElement('span');

      const strong = document.createElement('strong');
      strong.textContent = name;

      const small = document.createElement('small');
      small.textContent = record.section || 'No section';

      details.append(strong, small);
      studentWrapper.append(avatar, details);
      studentCell.appendChild(studentWrapper);

      const idCell = document.createElement('td');
      idCell.textContent = record.student_no || '—';

      const timeCell = document.createElement('td');
      timeCell.textContent = formatTime(record.scanned_at);

      const dateCell = document.createElement('td');
      dateCell.textContent = formatDate(record.scanned_at);

      const statusCell = document.createElement('td');
      const status = document.createElement('span');

      status.textContent = record.status || 'Unknown';
      status.className =
        record.status === 'Late'
          ? 'status status-late'
          : 'status status-present';

      statusCell.appendChild(status);

      row.append(
        studentCell,
        idCell,
        timeCell,
        dateCell,
        statusCell
      );

      tbody.appendChild(row);
    });
  }

  async function loadDashboard() {
    statElements.forEach(element => {
      element.textContent = '...';
    });

    showMessage('Loading live dashboard data...');

    try {
      const [dashboard, attendance] = await Promise.all([
        FaceTrackAPI.getDashboard(),
        FaceTrackAPI.getAttendance()
      ]);

      const values = [
        dashboard.total_students,
        dashboard.present_today,
        dashboard.late_today,
        dashboard.absent_today
      ];

      statElements.forEach((element, index) => {
        element.textContent = formatNumber(values[index]);
      });

      // Update today's breakdown
      const donutTotal = document.querySelector(
        '.donut-center strong'
      );

      if (donutTotal) {
        donutTotal.textContent = formatNumber(
          dashboard.total_students
        );
      }

      const breakdown = document.querySelectorAll(
        '.breakdown-list > div'
      );

      const breakdownValues = [
        dashboard.present_today,
        dashboard.late_today,
        dashboard.absent_today
      ];

      breakdown.forEach((item, index) => {
        const valueElement = item.querySelector('strong');

        if (!valueElement) return;

        const count = Number(breakdownValues[index] || 0);
        const total = Number(dashboard.total_students || 0);
        const percentage = total
          ? ((count / total) * 100).toFixed(1)
          : '0.0';

        valueElement.innerHTML = '';

        const countText = document.createTextNode(
          `${formatNumber(count)} `
        );

        const percentageElement = document.createElement('small');
        percentageElement.textContent = `${percentage}%`;

        valueElement.append(countText, percentageElement);
      });

      // Update recent attendance
      updateRecentAttendance(attendance);
      await loadAttendanceOverview();

      showMessage('Dashboard successfully connected to the database.');

      // Update page date
      const dateElement = document.querySelector(
        '.page-heading .eyebrow'
      );

      if (dateElement) {
        dateElement.textContent = new Date()
          .toLocaleDateString(undefined, {
            weekday: 'long',
            month: 'long',
            day: 'numeric',
            year: 'numeric'
          })
          .toUpperCase();
      }

    } catch (error) {
      console.error('[FaceTrack Dashboard]', error);

      showMessage(
        `Unable to load live dashboard data: ${error.message}`,
        'error'
      );

      statElements.forEach(element => {
        element.textContent = '—';
      });
    }
  }

  loadDashboard();
});
