export type QuickQuestion = {
  text: string;
};

export type QuestionCategory = {
  icon: string;
  title: string;
  questions: QuickQuestion[];
};

export const questionCategories: QuestionCategory[] = [
  {
    icon: "family_restroom",
    title: "婚姻家庭",
    questions: [
      { text: "离婚冷静期是多久？" },
      { text: "什么情况下可以申请离婚？" },
      { text: "夫妻共同财产如何分割？" },
    ],
  },
  {
    icon: "work",
    title: "劳动纠纷",
    questions: [
      { text: "被公司辞退能获得多少赔偿？" },
      { text: "加班费应该怎么计算？" },
      { text: "未签劳动合同有什么法律后果？" },
    ],
  },
  {
    icon: "gavel",
    title: "合同纠纷",
    questions: [
      { text: "合同违约金的法律规定是什么？" },
      { text: "什么情况下合同无效？" },
      { text: "口头合同有法律效力吗？" },
    ],
  },
  {
    icon: "directions_car",
    title: "交通事故",
    questions: [
      { text: "交通事故责任如何划分？" },
      { text: "交通事故可以要求哪些赔偿？" },
    ],
  },
  {
    icon: "assignment",
    title: "合同分析",
    questions: [
      { text: "这份合同的主要条款有哪些？" },
      { text: "合同中有没有不合理的条款？" },
      { text: "违约责任是如何约定的？" },
    ],
  },
];
