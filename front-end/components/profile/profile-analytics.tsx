"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "@/components/ui/app-link";
import {
  Activity,
  ArrowUpRight,
  Bookmark,
  ChartNoAxesCombined,
  Clock,
  Compass,
  Eye,
  Film,
  Heart,
  RefreshCw,
  Search,
  Sparkles,
  Star,
  ThumbsDown,
  Trash2,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, Pie, PieChart, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";
import { AnalyticsError, getUserAnalytics, type UserAnalytics } from "@/lib/analytics-api";
import styles from "./analytics.module.css";

const display = (value: number | null | undefined, suffix = "") =>
  value == null ? "—" : `${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix}`;
const humanize = (value: string) => value.replaceAll("_", " ");
const colors = ["#45d9ba", "#a99af5", "#71b4ee", "#efbf75", "#ea8ea7"];
function Panel({
  title,
  description,
  children,
  className = "",
  action,
}: {
  title: string;
  description: string;
  children: ReactNode;
  className?: string;
  action?: ReactNode;
}) {
  return (
    <Card className={`${styles.card} ${className}`}>
      <CardHeader className={styles.cardHeader}>
        <div>
          <h2>{title}</h2>
          <CardDescription>{description}</CardDescription>
        </div>
        {action}
      </CardHeader>
      <CardContent className={styles.cardBody}>{children}</CardContent>
    </Card>
  );
}
function Empty({ children }: { children: ReactNode }) {
  return (
    <div className={styles.empty}>
      <ChartNoAxesCombined size={26} aria-hidden />
      <p>{children}</p>
      <Link href="/discover">
        Explore titles <ArrowUpRight size={14} />
      </Link>
    </div>
  );
}
type ChartRow = { label: string; value: number };
function Columns({
  rows,
  label = "Interactions",
  color = colors[0],
  empty = "Your activity will appear here as you explore.",
}: {
  rows: ChartRow[];
  label?: string;
  color?: string;
  empty?: string;
}) {
  if (!rows.some((row) => row.value > 0)) return <Empty>{empty}</Empty>;
  return (
    <>
      <ChartContainer config={{ value: { label, color } }} className={styles.chart}>
        <BarChart
          accessibilityLayer
          data={rows}
          margin={{ top: 16, right: 6, left: -24, bottom: 0 }}
        >
          <CartesianGrid vertical={false} strokeDasharray="3 5" />
          <XAxis
            dataKey="label"
            tickLine={false}
            axisLine={false}
            tickMargin={12}
            tickFormatter={(value) =>
              /day$/.test(String(value)) || String(value).length > 8
                ? String(value).slice(0, 3)
                : String(value)
            }
          />
          <YAxis tickLine={false} axisLine={false} allowDecimals={false} tickMargin={8} />
          <ChartTooltip cursor={{ fill: "#ffffff06" }} content={<ChartTooltipContent />} />
          <Bar
            dataKey="value"
            fill="var(--color-value)"
            radius={[5, 5, 0, 0]}
            maxBarSize={36}
            isAnimationActive={false}
          />
        </BarChart>
      </ChartContainer>
      <details className={styles.dataTable}>
        <summary>View chart data</summary>
        <dl>
          {rows.map((row) => (
            <div key={row.label}>
              <dt>{row.label}</dt>
              <dd>{display(row.value)}</dd>
            </div>
          ))}
        </dl>
      </details>
    </>
  );
}
const metrics = [
  {
    key: "total_views",
    label: "Title views",
    icon: Eye,
    note: "Times you opened a movie or series. Repeat views count too.",
  },
  {
    key: "total_likes",
    label: "Likes",
    icon: Heart,
    note: "Positive reactions you have given to titles.",
  },
  {
    key: "total_dislikes",
    label: "Dislikes",
    icon: ThumbsDown,
    note: "Negative reactions that help shape your recommendations.",
  },
  {
    key: "total_ratings",
    label: "Ratings",
    icon: Star,
    note: "Rating interactions recorded for your account.",
  },
  {
    key: "total_watchlist",
    label: "Watchlist adds",
    icon: Bookmark,
    note: "Times you added a title to your watchlist.",
  },
  {
    key: "total_searches",
    label: "Searches",
    icon: Search,
    note: "Searches recorded while finding your next favorite.",
  },
  {
    key: "total_watchlist_removed",
    label: "Watchlist removals",
    icon: Trash2,
    note: "Times you removed a title from your watchlist.",
  },
] as const;

function Dashboard({ data }: { data: UserAnalytics }) {
  const [selected, setSelected] = useState(0);
  const [period, setPeriod] = useState<"week" | "day">("week");
  const activity = data.activity_summary;
  const metric = metrics[selected];
  const critic = data.critic_profile;
  const temporal = data.temporal_patterns;
  const content = data.content_type_breakdown;
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const rhythm =
    period === "week"
      ? days.map((label) => ({ label, value: temporal.day_of_week_breakdown[label] ?? 0 }))
      : Object.entries(temporal.time_of_day_breakdown).map(([label, row]) => ({
          label: humanize(label),
          value: row.count,
        }));
  const formats = [
    { label: "Movies", value: content.movie.count, fill: colors[0] },
    { label: "Series", value: content.tv.count, fill: colors[1] },
  ];
  const stats = [
    {
      label: "Total interactions",
      value: display(activity.total_events),
      note: "Every little discovery counts",
      icon: Activity,
    },
    {
      label: "Unique titles",
      value: display(activity.unique_titles),
      note: "Your ever-growing cinema universe",
      icon: Film,
    },
    {
      label: "Average rating",
      value: display(activity.average_rating),
      note: "Your personal score · out of 10",
      icon: Star,
    },
    {
      label: "Top genre",
      value: data.top_genre ?? "Still discovering",
      note: "The stories you gravitate toward",
      icon: Compass,
    },
  ];
  return (
    <>
      {activity.total_events === 0 && (
        <div className={styles.welcome}>
          <Sparkles size={22} />
          <div>
            <strong>Your cinema story starts here.</strong>
            <p>Explore, react, and save a few titles to bring your dashboard to life.</p>
          </div>
          <Link href="/discover">
            Discover titles <ArrowUpRight size={16} />
          </Link>
        </div>
      )}
      <div className={styles.stats}>
        {stats.map((stat, index) => (
          <Card key={stat.label} className={styles.stat}>
            <div className={styles.statTop}>
              <span>{stat.label}</span>
              <span
                className={styles.statIcon}
                style={{ color: colors[index], background: `${colors[index]}14` }}
              >
                <stat.icon size={18} />
              </span>
            </div>
            <strong>{stat.value}</strong>
            <p>{stat.note}</p>
          </Card>
        ))}
      </div>
      <div className={styles.grid}>
        <Panel
          title="Your activity rhythm"
          description="When your curiosity comes alive · all-time activity"
          className={styles.wide}
          action={
            <div className={styles.segmented} aria-label="Activity grouping">
              {(
                [
                  ["week", "Weekday"],
                  ["day", "Time of day"],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  aria-pressed={period === value}
                  onClick={() => setPeriod(value)}
                >
                  {label}
                </button>
              ))}
            </div>
          }
        >
          <div className={styles.chartHeadline}>
            <strong>{display(temporal.total_events)}</strong>
            <span>recorded interactions</span>
            <span className={styles.pill}>
              <Clock size={12} /> {temporal.peak_day_of_week ?? "Finding your rhythm"}
            </span>
          </div>
          <Columns rows={rhythm} />
          <div className={styles.cardNote}>
            <span className={styles.dot} />{" "}
            {temporal.peak_time_of_day
              ? `Most active in the ${humanize(temporal.peak_time_of_day).toLowerCase()}`
              : "Your peak time appears as you explore"}
            <span>Service time zone</span>
          </div>
        </Panel>
        <Panel title="Movies & series" description="Your favorite way to get lost in a story">
          {content.total_items > 0 ? (
            <>
              <div className={styles.donutWrap}>
                <ChartContainer
                  config={{
                    value: { label: "Titles" },
                    Movies: { label: "Movies", color: colors[0] },
                    Series: { label: "Series", color: colors[1] },
                  }}
                  className={styles.donut}
                >
                  <PieChart accessibilityLayer>
                    <ChartTooltip content={<ChartTooltipContent nameKey="label" hideLabel />} />
                    <Pie
                      data={formats}
                      dataKey="value"
                      nameKey="label"
                      innerRadius="72%"
                      outerRadius="92%"
                      paddingAngle={4}
                      strokeWidth={0}
                      isAnimationActive={false}
                    />
                  </PieChart>
                </ChartContainer>
                <div className={styles.donutLabel}>
                  <strong>{display(content.total_items)}</strong>
                  <span>titles explored</span>
                </div>
              </div>
              <div className={styles.legend}>
                {formats.map((row, index) => (
                  <div key={row.label}>
                    <span>
                      <i style={{ background: row.fill }} />
                      {row.label}
                    </span>
                    <strong>
                      {display(row.value)}{" "}
                      <small>
                        {display(
                          index === 0 ? content.movie.percentage : content.tv.percentage,
                          "%",
                        )}
                      </small>
                    </strong>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <Empty>Open a movie or series to discover your preferred format.</Empty>
          )}
        </Panel>
        <Panel
          title="Your taste, decoded"
          description="A profile shaped by what moves you"
          className={styles.personaCard}
          action={<Sparkles size={20} />}
        >
          <span className={styles.badge}>YOUR CINEMA PERSONA</span>
          <h3 className={styles.persona}>{data.taste_persona}</h3>
          <p className={styles.muted}>Every title you explore adds another detail to your story.</p>
          <Link href="/discover" className={styles.explore}>
            Find your next favorite <ArrowUpRight size={16} />
          </Link>
          <div className={styles.personaFooter}>
            <Compass size={17} />
            <span>
              {data.top_genre
                ? `Rooted in ${data.top_genre.toLowerCase()}. Open to discovery.`
                : "A world of stories is waiting for you."}
            </span>
          </div>
        </Panel>
        <Panel
          title="Genre affinity"
          description="The genres that make up your taste"
          className={styles.wide}
        >
          {data.genre_affinity.length ? (
            <ul className={styles.affinities}>
              {[...data.genre_affinity]
                .sort((a, b) => b.share_percentage - a.share_percentage)
                .map((row, index) => (
                  <li key={row.genre_id}>
                    <div>
                      <span>
                        <i style={{ background: colors[index % colors.length] }} />
                        {row.genre_name}
                      </span>
                      <strong>{display(row.share_percentage, "%")}</strong>
                    </div>
                    <div className={styles.track}>
                      <span
                        style={{
                          width: `${Math.max(0, Math.min(100, row.share_percentage))}%`,
                          background: colors[index % colors.length],
                        }}
                      />
                    </div>
                    <small>Affinity score {display(row.affinity_score)}</small>
                  </li>
                ))}
            </ul>
          ) : (
            <Empty>Your favorite genres take shape with each interaction.</Empty>
          )}
        </Panel>
        <Panel
          title="Your interactions"
          description="Small actions. A more personal experience."
          className={styles.full}
        >
          <div className={styles.tiles}>
            {metrics.map((item, index) => (
              <button
                key={item.key}
                aria-pressed={selected === index}
                onClick={() => setSelected(index)}
              >
                <item.icon size={17} />
                <span>{item.label}</span>
                <strong>{display(activity[item.key])}</strong>
              </button>
            ))}
          </div>
          <div className={styles.selection} aria-live="polite">
            <metric.icon size={16} />
            <strong>{metric.label}</strong>
            <span>{metric.note}</span>
          </div>
        </Panel>
        <Panel title="Ratings you give" description="Your scores, from tough love to five stars">
          <Columns
            label="Ratings"
            color={colors[1]}
            empty="Rate a title to start your rating distribution."
            rows={[...data.rating_distribution]
              .sort((a, b) => a.rating_bucket - b.rating_bucket)
              .map((row) => ({ label: `${row.rating_bucket}/10`, value: row.count }))}
          />
        </Panel>
        <Panel title="Your cinema eras" description="The decades you keep coming back to">
          <Columns
            label="Titles"
            color={colors[2]}
            rows={[...data.decade_breakdown]
              .sort((a, b) => a.decade.localeCompare(b.decade))
              .map((row) => ({ label: row.decade, value: row.count }))}
          />
        </Panel>
        <Panel
          title="Your inner critic"
          description="Your ratings alongside the catalog consensus"
          action={<Star size={18} className={styles.gold} />}
        >
          <h3 className={styles.subtitle}>{critic.critic_persona}</h3>
          <div className={styles.comparison}>
            <div>
              <span>You</span>
              <strong>{display(critic.user_average)}</strong>
            </div>
            <span>vs</span>
            <div>
              <span>Catalog</span>
              <strong>{display(critic.catalog_average)}</strong>
            </div>
          </div>
          <dl className={styles.details}>
            <div>
              <dt>Compared titles</dt>
              <dd>{display(critic.rated_titles_count)}</dd>
            </div>
            <div>
              <dt>Rating difference</dt>
              <dd>{critic.rated_titles_count ? display(critic.divergence_delta) : "—"}</dd>
            </div>
          </dl>
          <p className={styles.muted}>Scores out of 10, compared across the same titles.</p>
        </Panel>
        <Panel
          title="A closer look at engagement"
          description="How you discover, save, and respond to stories"
          className={styles.wide}
        >
          <dl className={styles.engagement}>
            {[
              [
                "Views per search",
                display(data.engagement_metrics.discovery_ratio, "×"),
                "From searching to discovering",
              ],
              [
                "Watchlist retention",
                display(data.engagement_metrics.watchlist_retention_rate, "%"),
                "Saved titles you keep around",
              ],
              [
                "Positive reactions",
                display(data.engagement_metrics.sentiment_approval_rate, "%"),
                "The stories that win you over",
              ],
              [
                "Ratings per view",
                display(data.engagement_metrics.rating_completion_rate, "%"),
                "Discoveries you give a score",
              ],
            ].map(([label, value, note]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
                <p>{note}</p>
              </div>
            ))}
          </dl>
          <p className={styles.muted}>
            A dash means there isn’t enough activity to calculate this metric.
          </p>
        </Panel>
        <Panel title="All recorded actions" description="A complete breakdown of your activity">
          <dl className={styles.details}>
            {Object.entries(activity.action_breakdown).map(([label, value]) => (
              <div key={label}>
                <dt>{humanize(label)}</dt>
                <dd>{display(value)}</dd>
              </div>
            ))}
          </dl>
          {!Object.keys(activity.action_breakdown).length && (
            <Empty>No recorded actions yet.</Empty>
          )}
        </Panel>
      </div>
      <footer className={styles.timestamp}>
        <span>
          <i className={styles.dot} /> Automatically refreshes every 15 seconds
        </span>
        <span>
          Updated{" "}
          {Number.isNaN(Date.parse(data.generated_at))
            ? "recently"
            : new Date(data.generated_at).toLocaleString()}
        </span>
      </footer>
    </>
  );
}
export function ProfileAnalytics() {
  const [state, setState] = useState<{ data?: UserAnalytics; error?: AnalyticsError }>({});
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    const refresh = async () => {
      if (pending || controller.signal.aborted) return;
      pending = true;
      try {
        const data = await getUserAnalytics(controller.signal);
        if (!controller.signal.aborted) setState({ data });
      } catch (error) {
        if (!controller.signal.aborted)
          setState({
            error:
              error instanceof AnalyticsError
                ? error
                : new AnalyticsError(0, "Your analytics couldn’t load. Please try again."),
          });
      } finally {
        pending = false;
      }
    };
    const refreshVisible = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    void refresh();
    // Activity reaches AI asynchronously through Django's outbox worker.
    const interval = window.setInterval(refreshVisible, 15_000);
    const changed = () => {
      controller.abort();
      setState({});
      setAttempt((value) => value + 1);
    };
    const storage = (event: StorageEvent) => {
      if (event.key === "auth-session-event" || event.key === null) changed();
    };
    window.addEventListener("auth-session-changed", changed);
    window.addEventListener("storage", storage);
    window.addEventListener("focus", refreshVisible);
    document.addEventListener("visibilitychange", refreshVisible);
    return () => {
      controller.abort();
      window.clearInterval(interval);
      window.removeEventListener("auth-session-changed", changed);
      window.removeEventListener("storage", storage);
      window.removeEventListener("focus", refreshVisible);
      document.removeEventListener("visibilitychange", refreshVisible);
    };
  }, [attempt]);
  return (
    <main className={`dark ${styles.page}`}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <div>
            <p className={styles.eyebrow}>YOUR PERSONAL CINEMA JOURNAL</p>
            <h1>
              A little more <span>you.</span>
            </h1>
            <p className={styles.muted}>
              Your stories, your taste, your cinema habits. All in one place.
            </p>
          </div>
          <div className={styles.headingActions}>
            <span className={styles.period}>All time</span>
            <Button
              variant="outline"
              onClick={() => {
                setState({});
                setAttempt((value) => value + 1);
              }}
              disabled={!state.data && !state.error}
            >
              <RefreshCw size={15} />
              Refresh analytics
            </Button>
          </div>
        </div>
        {state.error ? (
          <div role="alert" className={styles.card}>
            <h2>{state.error.message}</h2>
            {state.error.status === 401 ? (
              <Link href="/login?next=%2Fprofile%2Fanalytics">Sign in to continue →</Link>
            ) : (
              <button
                onClick={() => {
                  setState({});
                  setAttempt((value) => value + 1);
                }}
              >
                Try again
              </button>
            )}
          </div>
        ) : state.data ? (
          <Dashboard data={state.data} />
        ) : (
          <div role="status" className={styles.loading}>
            <span>Loading your analytics…</span>
            <div className={styles.skeletonGrid}>
              {Array.from({ length: 7 }, (_, index) => (
                <div key={index} />
              ))}
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
