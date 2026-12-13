document.addEventListener("DOMContentLoaded", () => {
    // 모바일 내비게이션 토글
    const navToggle = document.getElementById("navToggle");
    const mainNav = document.getElementById("mainNav");
    if (navToggle && mainNav) {
        navToggle.addEventListener("click", () => {
            const isOpen = mainNav.classList.toggle("open");
            navToggle.setAttribute("aria-expanded", String(isOpen));
        });
    }

    // 등록·수정·삭제 폼: 제출 후 버튼을 잠가 두 번 눌러도 한 번만 처리
    document.querySelectorAll('form[method="post"], form[method="POST"]').forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (form.dataset.submitting === "1") {
                event.preventDefault();
                return;
            }
            form.dataset.submitting = "1";
            form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach((btn) => {
                btn.disabled = true;
                btn.classList.add("is-submitting");
            });
        });
    });
    // 뒤로 가기로 돌아온 페이지는 다시 제출할 수 있게 복구
    window.addEventListener("pageshow", () => {
        document.querySelectorAll("form[data-submitting]").forEach((form) => {
            delete form.dataset.submitting;
            form.querySelectorAll("button[disabled].is-submitting, input[disabled].is-submitting").forEach((btn) => {
                btn.disabled = false;
                btn.classList.remove("is-submitting");
            });
        });
    });

    // 테이블 행 클릭 시 상세 페이지 이동 (버튼/링크 클릭은 제외)
    document.querySelectorAll("tr.clickable-row[data-href]").forEach((row) => {
        row.addEventListener("click", (event) => {
            if (event.target.closest("a, button, input, select, [data-no-row-nav]")) {
                return;
            }
            window.location.href = row.dataset.href;
        });
    });

    // 페이지당 개수 변경 시 즉시 재조회
    document.querySelectorAll("select[data-per-page-select]").forEach((sel) => {
        sel.addEventListener("change", () => {
            const url = new URL(window.location.href);
            url.searchParams.set("per_page", sel.value);
            url.searchParams.set("page", "1");
            window.location.href = url.toString();
        });
    });

    // 주문 등록 폼: 회원 선택 시 기본 수령인 정보 자동 채우기 & 상품 선택 시 단가/재고/예상금액 표시
    const orderForm = document.getElementById("orderCreateForm");
    if (orderForm) {
        const memberSelect = document.getElementById("member_id");
        const receiverName = document.getElementById("receiver_name");
        const receiverPhone = document.getElementById("receiver_phone");
        const shippingAddr = document.getElementById("shipping_address");
        const fillMemberBtn = document.getElementById("fillMemberAddrBtn");

        const applyMemberInfo = (forceOverwrite = false) => {
            if (!memberSelect) return;
            const opt = memberSelect.options[memberSelect.selectedIndex];
            if (!opt || !opt.value) return;
            if (forceOverwrite || !receiverName.value.trim()) {
                receiverName.value = opt.dataset.name || "";
            }
            if (forceOverwrite || !receiverPhone.value.trim()) {
                receiverPhone.value = opt.dataset.phone || "";
            }
            if (forceOverwrite || !shippingAddr.value.trim()) {
                shippingAddr.value = opt.dataset.address || "";
            }
        };

        if (memberSelect) {
            memberSelect.addEventListener("change", () => applyMemberInfo(true));
        }
        if (fillMemberBtn) {
            fillMemberBtn.addEventListener("click", () => applyMemberInfo(true));
        }

        const productSelect = document.getElementById("product_id");
        const qtyInput = document.getElementById("order_qty");
        const previewPrice = document.getElementById("previewUnitPrice");
        const previewStock = document.getElementById("previewStock");
        const previewTotal = document.getElementById("previewTotalAmount");

        const updateOrderPreview = () => {
            if (!productSelect || !qtyInput) return;
            const opt = productSelect.options[productSelect.selectedIndex];
            if (!opt || !opt.value) {
                if (previewPrice) previewPrice.textContent = "-";
                if (previewStock) previewStock.textContent = "-";
                if (previewTotal) previewTotal.textContent = "0원";
                return;
            }
            const price = parseInt(opt.dataset.price || "0", 10);
            const stock = parseInt(opt.dataset.stock || "0", 10);
            const unit = opt.dataset.unit || "";
            const qty = Math.max(0, parseInt(qtyInput.value || "0", 10) || 0);

            if (previewPrice) previewPrice.textContent = `${price.toLocaleString("ko-KR")}원 (${unit})`;
            if (previewStock) previewStock.textContent = `${stock.toLocaleString("ko-KR")}개`;
            if (previewTotal) previewTotal.textContent = `${(price * qty).toLocaleString("ko-KR")}원`;
        };

        if (productSelect) productSelect.addEventListener("change", updateOrderPreview);
        if (qtyInput) qtyInput.addEventListener("input", updateOrderPreview);
        updateOrderPreview();
    }
});
