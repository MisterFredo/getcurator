"use client";

import type {ReactNode} from "react";
import Link from "next/link";
import {usePathname} from "next/navigation";
import {
  Archive, BarChart3, BookOpen, Brain, Building2, CalendarDays, Database, Gauge, Globe,
  Languages, Layers, LayoutTemplate, Library, Link as LinkIcon, Link2, Newspaper,
  PenLine, Puzzle, Sparkles, Tags, Users,
} from "lucide-react";
import type {LucideIcon} from "lucide-react";

type NavChild = {href: string; label: string; exact?: boolean; aliases?: string[]};
type NavItem = NavChild & {icon: LucideIcon; children?: NavChild[]};
type NavSection = {title: string; items: NavItem[]};

const sections: NavSection[] = [
  {
    title: "Pilotage",
    items: [
      {href: "/admin/cockpit", label: "Cockpit", icon: Gauge},
      {href: "/admin/editorial/opportunities/monday", label: "File du lundi", icon: CalendarDays},
      {href: "/admin/editorial/articles", label: "Panneau de rédaction", icon: PenLine},
      {href: "/admin/digest", label: "Digest", icon: LayoutTemplate},
      {href: "/admin/monthly", label: "Monthly", icon: BarChart3, aliases: ["/admin/production/monthly"]},
    ],
  },
  {
    title: "Intelligence",
    items: [
      {href: "/admin/editorial", label: "Editorial", icon: Newspaper, exact: true, children: [
        {href: "/admin/editorial", label: "Éditoriaux", exact: true},
        {href: "/admin/editorial/opportunities", label: "Opportunités", exact: true},
        {href: "/admin/editorial/dossiers", label: "Dossiers"},
      ]},
      {href: "/admin/survey", label: "Survey", icon: Sparkles, children: [
        {href: "/admin/survey", label: "Vue d’ensemble", exact: true},
        {href: "/admin/survey/research", label: "Recherche sur un sujet", exact: true, aliases: ["/admin/touch"]},
        {href: "/admin/survey/documents", label: "Analyse de documents", exact: true, aliases: ["/admin/production"]},
        {href: "/admin/survey/research/reports", label: "Rapports de recherche", aliases: ["/admin/touch/reports"]},
        {href: "/admin/survey/documents/reports", label: "Analyses enregistrées", aliases: ["/admin/production/reports"]},
      ]},
      {href: "/admin/veille", label: "Suivi des acteurs", icon: Globe},
    ],
  },
  {
    title: "Acquisition & contenus",
    items: [
      {href: "/admin/discovery", label: "Discovery", icon: Globe, children: [
        {href: "/admin/discovery", label: "Médias", exact: true},
        {href: "/admin/discovery/corpo", label: "Suivi des acteurs", exact: true},
        {href: "/admin/discovery/corpo/mentions", label: "Mentions"},
      ]},
      {href: "/admin/content/stock", label: "Stock", icon: Archive},
      {href: "/admin/translation", label: "Translation", icon: Languages},
      {href: "/admin/content", label: "Contents", icon: Layers, exact: true},
    ],
  },
  {
    title: "Knowledge",
    items: [
      {href: "/admin/library", label: "Library", icon: Library, children: [
        {href: "/admin/library", label: "Documents PDF", exact: true},
        {href: "/admin/library/corpo", label: "Corpo"},
      ]},
      {href: "/admin/knowledge", label: "Knowledge", icon: Brain},
    ],
  },
  {
    title: "Reference Data",
    items: [
      {href: "/admin/source", label: "Sources", icon: LinkIcon},
      {href: "/admin/company", label: "Companies", icon: Building2},
      {href: "/admin/contact", label: "Contacts", icon: Users},
      {href: "/admin/solution", label: "Solutions", icon: Puzzle},
      {href: "/admin/topic", label: "Topics", icon: Tags},
      {href: "/admin/concept", label: "Concepts", icon: BookOpen},
      {href: "/admin/numbers", label: "Numbers", icon: BarChart3},
    ],
  },
  {
    title: "Administration",
    items: [
      {href: "/admin/users", label: "Users", icon: Users},
      {href: "/admin/matching", label: "Matching", icon: Link2},
      {href: "/admin/vector", label: "Vectorization", icon: Database},
    ],
  },
];

export default function AdminShell({children}: {children: ReactNode}) {
  const pathname = usePathname();

  function active(item: NavChild) {
    return [item.href, ...(item.aliases ?? [])].some(href =>
      !!pathname && (pathname === href || (!item.exact && pathname.startsWith(`${href}/`))),
    );
  }

  function linkClass(selected: boolean) {
    return `flex items-center gap-3 px-3 py-2 rounded transition ${
      selected ? "bg-white text-ratecard-blue font-semibold" : "hover:bg-ratecard-green/20"
    }`;
  }

  return (
    <div className="min-h-screen flex">
      <aside className="w-64 shrink-0 bg-ratecard-blue text-white p-6 flex flex-col">
        <div className="mb-8">
          <h1 className="text-xl font-semibold">GetCurator Admin</h1>
          <p className="text-xs opacity-80 mt-1">Knowledge Platform</p>
        </div>
        <nav className="flex-1 overflow-y-auto space-y-8" aria-label="Administration">
          {sections.map(section => (
            <div key={section.title}>
              <div className="text-xs uppercase tracking-wider opacity-50 mb-2 px-3">{section.title}</div>
              <div className="space-y-1">
                {section.items.map(item => {
                  const Icon = item.icon;
                  if (item.children) {
                    return (
                      <div key={item.href}>
                        <div className={`flex items-center gap-3 px-3 py-2 ${
                          active(item) || item.children.some(active) ? "font-semibold" : ""
                        }`}>
                          <Icon size={18}/><span>{item.label}</span>
                        </div>
                        <div className="ml-5 pl-3 border-l border-white/20 space-y-1">
                          {item.children.map(child => {
                            const selected = active(child);
                            return <Link key={child.href} href={child.href} aria-current={selected ? "page" : undefined}
                              className={linkClass(selected)}>{child.label}</Link>;
                          })}
                        </div>
                      </div>
                    );
                  }
                  const selected = active(item);
                  return <Link key={item.href} href={item.href} aria-current={selected ? "page" : undefined}
                    className={linkClass(selected)}><Icon size={18}/><span>{item.label}</span></Link>;
                })}
              </div>
            </div>
          ))}
        </nav>
        <div className="pt-8 text-xs opacity-60">© {new Date().getFullYear()} GetCurator</div>
      </aside>
      <main className="min-w-0 flex-1 p-10 bg-gray-50">{children}</main>
    </div>
  );
}
