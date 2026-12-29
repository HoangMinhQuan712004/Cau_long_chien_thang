"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import type { PublicPrices } from "@/lib/api/server";
import { errorText } from "@/lib/api/write";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/format";
import { priceTables, rangeText, type HourRow, type PriceTableData } from "./price-board";
import { getPriceTable, type Read } from "./requests";

// Nút "Bảng giá" ở đầu thẻ Lịch sân và hộp bảng giá, xếp như bảng treo ở sân (người dùng 29/12).

const DAY_GROUPS = [
  { key: "weekday", label: "Thứ 2 – Thứ 6", short: "T2 – T6" },
  { key: "weekend", label: "Thứ 7 – CN", short: "T7 – CN" },
  { key: "holiday", label: "Lễ, Tết", short: "Lễ, Tết" },
] as const;

/** Trạng thái mở nằm riêng ở đây: mở / đóng hộp không đụng tới lưới, ô đang chọn hay ngày. */
export function PriceButton({ date, dateLabel }: { date: string; dateLabel: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {/* 44px thật (không phải rem): màn này chữ gốc trên điện thoại chỉ khoảng 15px */}
      <Button type="button" variant="secondary" aria-haspopup="dialog" onClick={() => setOpen(true)} className="shrink-0 self-center whitespace-nowrap text-primary max-lg:min-h-[44px] max-sm:px-3.5 max-sm:text-ui">
        Bảng giá
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Bảng giá thuê sân" subtitle={dateLabel} size="wide" sheet>
        <PriceBoard key={date} date={date} />
      </Modal>
    </>
  );
}

/** Tải giá mỗi lần hộp mở (Modal chỉ dựng phần thân khi mở). Kết quả luôn gắn với ngày đã hỏi, lượt về trễ của ngày khác thì bỏ. */
export function PriceBoard({ date }: { date: string }) {
  const frameRef = useRef<HTMLDivElement>(null);
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<{ date: string; result: Read<PublicPrices> } | null>(null);
  useEffect(() => {
    let live = true;
    void getPriceTable(date).then((result) => {
      if (live) setLoaded({ date, result });
    });
    return () => {
      live = false;
    };
  }, [date, attempt]);

  function retry() {
    // Nút sắp bị gỡ ⇒ đưa tiêu điểm sang khung bao (còn nguyên qua mọi trạng thái), bàn phím không phải Tab lại từ đầu
    frameRef.current?.focus();
    setLoaded(null);
    setAttempt((n) => n + 1);
  }

  const result = loaded?.date === date ? loaded.result : null;
  return (
    <div ref={frameRef} tabIndex={-1} className="outline-none">
      {!result ? (
        <p role="status" className="py-16 text-center text-sm text-muted">
          Đang tải bảng giá…
        </p>
      ) : !result.ok ? (
        <div className="space-y-3 py-6 text-center">
          <Alert className="text-left">{errorText(result.error)}</Alert>
          <Button type="button" variant="secondary" className="max-lg:min-h-[44px]" onClick={retry}>
            Thử lại
          </Button>
        </div>
      ) : (
        <PriceTables data={result.data} />
      )}
    </div>
  );
}

export function PriceTables({ data }: { data: PublicPrices }) {
  const tables = data.prices.length ? priceTables(data) : [];
  if (!tables.length) return <p className="py-10 text-center text-sm text-muted">Bảng giá đang được cập nhật.</p>;
  return (
    // Tràn sát mép hộp như mẫu: bỏ phần đệm của thân hộp, chỉ chừa thanh home của iPhone
    <div className="-mx-5 -mt-5 -mb-6 divide-y divide-border-strong pb-[env(safe-area-inset-bottom)]">
      {tables.map((table) => (
        <PriceTable key={table.types[0].code} data={data} table={table} split={tables.length > 1} />
      ))}
    </div>
  );
}

/** Một bảng cho các loại sân cùng giờ; `split`: có nhiều bảng ⇒ ghi tên loại sân lên đầu bảng. */
function PriceTable({ data, table, split }: { data: PublicPrices; table: PriceTableData; split: boolean }) {
  const { types, rows, opening, varies } = table;
  const names = types.map((t) => t.name).join(", ");
  const priceOf = (type: string, day: string, band: string) =>
    data.prices.find((p) => p.resource_type_code === type && p.day_type === day && p.band === band)?.price_per_hour;
  // Từ 3 loại sân bảng rộng hơn màn điện thoại ⇒ chỉ bảng cuộn ngang; cho phím mũi tên cuộn được
  const scroll = types.length > 2 ? { role: "region", "aria-label": `Bảng giá ${names}`, tabIndex: 0 } : {};

  return (
    <section>
      <div {...scroll} className="overflow-x-auto focus-ring-inset">
        <table className="w-full text-left tabular-nums">
          <caption className={split ? "px-5 py-3 text-left font-bold" : "sr-only"}>
            {names}
            <span className="sr-only">: giá thuê sân, đồng một giờ</span>
          </caption>
          <thead className="bg-appbar text-ui text-cta">
            <tr>
              <th scope="col" className="py-2.5 pr-2 pl-4 font-bold sm:px-5">
                Thứ
              </th>
              <th scope="col" className="px-2 py-2.5 font-bold sm:px-4">
                Khung giờ
              </th>
              {types.map((t) => (
                <th key={t.code} scope="col" className="px-2 py-2.5 text-right font-bold last:pr-4 sm:px-4 sm:last:pr-5">
                  {/* Đủ chỗ cho "Sân thường" trên một dòng; tên dài hơn thì tự xuống dòng */}
                  <span className="block min-w-20">{t.name}</span>
                  <span className="block text-2xs font-normal text-surface/80">{t.resource_count} sân</span>
                </th>
              ))}
            </tr>
          </thead>
          {DAY_GROUPS.map((group) => {
            const viewing = data.day_type === group.key;
            return (
              <tbody key={group.key} className={cn("border-t border-border-strong", viewing && "bg-primary-soft")}>
                {rows.map((row, i) => (
                  <tr key={row.band} className={i ? "border-t" : undefined}>
                    {i === 0 ? (
                      <th
                        scope="rowgroup"
                        rowSpan={rows.length}
                        className={cn("border-r py-2.5 pr-2 pl-4 text-ui font-bold sm:px-5 sm:text-sm", viewing && "shadow-[inset_4px_0_0_var(--primary)]")}
                      >
                        <span className="whitespace-nowrap sm:hidden">{group.short}</span>
                        <span className="hidden whitespace-nowrap sm:inline">{group.label}</span>
                        {viewing ? <span className="block text-2xs font-semibold text-primary">Ngày đang xem</span> : null}
                      </th>
                    ) : null}
                    <th scope="row" className="px-2 py-2.5 text-ui font-medium sm:px-4 sm:text-sm">
                      <Hours row={row} />
                    </th>
                    {types.map((t) => {
                      const price = priceOf(t.code, group.key, row.band);
                      return (
                        <td key={t.code} className="px-2 py-2.5 text-right text-sm font-bold whitespace-nowrap last:pr-4 sm:px-4 sm:text-base sm:last:pr-5">
                          {price == null ? "—" : `${formatNumber(price)}đ`}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            );
          })}
        </table>
      </div>
      <p className="border-t px-4 py-3 text-ui text-muted sm:px-5">
        Giá tính theo giờ.{opening ? ` Mở cửa ${opening}.` : ""}
        {varies ? " Giờ có thể khác nhau giữa các sân, xem giá từng ô trên lịch." : ""}
      </p>
    </section>
  );
}

/** "5h – 7h, 17h – 21h" + nhãn cao điểm; xuống dòng giữa các khoảng, không ngắt trong một khoảng. */
function Hours({ row }: { row: HourRow }) {
  return (
    <>
      {row.ranges
        ? row.ranges.map((range, i, all) => (
            <Fragment key={range[0]}>
              {i ? " " : null}
              <span className="whitespace-nowrap">
                {rangeText(range)}
                {i < all.length - 1 ? "," : ""}
              </span>
            </Fragment>
          ))
        : "—"}
      {row.band === "peak" ? (
        <span className="rounded-md bg-accent-soft px-1.5 py-0.5 text-2xs font-semibold whitespace-nowrap text-accent-fg max-sm:mt-1 max-sm:table sm:ml-2">Cao điểm</span>
      ) : null}
    </>
  );
}
